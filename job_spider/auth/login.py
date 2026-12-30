"""保存登录态到 auth/states/<site>/account.json。

默认用 Playwright 开一个 Chrome 手动登录；有些站点会检测自动化环境并跳空白页，
这时可以用 --cdp 从已经手动打开的调试 Chrome 里读 cookie 和页面 token：
    python -m job_spider.auth.login site_a "https://www.site-a.example.com/login"
    python -m job_spider.auth.login site_b --cdp 9222
--cdp 模式只发 Network.getAllCookies 和 Runtime.evaluate 两个命令，不接管页面。
"""
import argparse
import json
import os
import urllib.request
from urllib.parse import urlparse

from job_spider.pools.single import ROOT
from job_spider.site_config import SITES


def _read_page_token(pages):
    for pg in pages:
        try:
            token = pg.evaluate("(window._PAGE && window._PAGE.token) || ''") or ""
        except Exception:
            token = ""
        if token:
            return str(token).split("|")[0]
    return ""


def _old_meta(out):
    try:
        with open(out, encoding="utf-8") as f:
            return (json.load(f).get("_meta") or {})
    except Exception:
        return {}


def _write_state(out, state):
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def login_with_playwright(site, login_url, out):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("缺 playwright：pip install playwright")
        return
    prof_dir = os.path.join(ROOT, "auth", "browser_profiles", site)
    os.makedirs(prof_dir, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            prof_dir, channel="chrome", headless=False,
            viewport={"width": 1366, "height": 850},
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(login_url, wait_until="domcontentloaded")
        print("当前页面:", page.url)
        print("在打开的浏览器里完成登录；若登录页自动跳回首页，说明这个浏览器 profile 里已经是登录态。")
        input("登录/进入目标页面后按回车保存… ")
        page_token = _read_page_token(ctx.pages)
        state = ctx.storage_state()
        if page_token:
            state["_meta"] = {"page_token": page_token}
            print("已抓到页面 token")
        else:
            old = _old_meta(out)
            if old.get("page_token"):
                state["_meta"] = {"page_token": old["page_token"]}
                print("没抓到新的页面 token，保留旧值（可能已过期）")
        _write_state(out, state)
        print("已保存登录态:", out, "| cookies:", len(state.get("cookies") or []),
              "| 含页面 token:", bool((state.get("_meta") or {}).get("page_token")))
        ctx.close()


# ---------------- 原始 CDP（从已打开的 Chrome 读） ----------------

def _cdp_call(ws, mid, method, params=None):
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == mid:
            if "error" in msg:
                raise RuntimeError("%s: %s" % (method, msg["error"]))
            return msg.get("result", {})


def _to_state_cookie(c):
    same = c.get("sameSite")
    if same not in ("Strict", "Lax", "None"):
        same = "Lax"
    return {
        "name": c.get("name", ""),
        "value": c.get("value", ""),
        "domain": c.get("domain", ""),
        "path": c.get("path", "/"),
        "expires": c.get("expires", -1),
        "httpOnly": bool(c.get("httpOnly")),
        "secure": bool(c.get("secure")),
        "sameSite": same,
    }


def _site_suffix(domain):
    d = (domain or "").lower()
    if d.startswith("www."):
        d = d[4:]
    return d


def _domain_match(dom, suffix):
    dom = (dom or "").lstrip(".").lower()
    return bool(suffix) and (dom == suffix or dom.endswith("." + suffix))


def login_from_cdp(site, port, out):
    try:
        import websocket
    except ImportError:
        print("缺 websocket-client：pip install websocket-client")
        return
    base = "http://127.0.0.1:%d" % port
    try:
        with urllib.request.urlopen(base + "/json/list", timeout=3) as r:
            targets = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print("连不上 %s（%s: %s）" % (base, type(e).__name__, e))
        print("请确认 Chrome 是用 --remote-debugging-port=%d 启动的，并且还没关。" % port)
        return

    pages = [
        t for t in targets
        if t.get("type") == "page"
        and not (t.get("url") or "").startswith(("devtools://", "chrome-extension://"))
    ]
    suffix = _site_suffix((SITES.get(site) or {}).get("domain") or "")
    if suffix:
        matched = [t for t in pages if _domain_match(urlparse(t.get("url") or "").hostname, suffix)]
        pages = matched or pages
    if not pages:
        print("调试端口 %d 上没有可用的 page target，先在 Chrome 里打开目标站点再试。" % port)
        return

    page = pages[0]
    if suffix and not _domain_match(urlparse(page.get("url") or "").hostname, suffix):
        print("提示：当前页面不是目标站点（%s），可能抓不到页面 token。" % (page.get("url") or "")[:80])

    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=15)
    try:
        cookies_res = _cdp_call(ws, 1, "Network.getAllCookies")
        token_res = _cdp_call(ws, 2, "Runtime.evaluate", {
            "expression": "(window._PAGE && window._PAGE.token) ? String(window._PAGE.token) : ''",
            "returnByValue": True,
        })
    finally:
        try:
            ws.close()
        except Exception:
            pass

    cookies = []
    seen = set()
    for c in cookies_res.get("cookies", []):
        name = c.get("name")
        if not name:
            continue
        if suffix and not _domain_match(c.get("domain"), suffix):
            continue
        key = ((c.get("domain") or "").lstrip(".").lower(), c.get("path"), name)
        if key in seen:
            continue
        seen.add(key)
        cookies.append(_to_state_cookie(c))
    if not cookies:
        print("没读到 %s 的 cookie，确认 Chrome 里已打开并登录目标站点。" % site)
        return

    token = (((token_res.get("result") or {}).get("value")) or "").strip()
    meta = {}
    if token:
        meta["page_token"] = token.split("|")[0]
    flag = next((c["value"] for c in cookies if c["name"] == "client_flag"), "")
    if flag:
        meta["client_token"] = flag
    old = _old_meta(out)
    if not meta.get("page_token") and old.get("page_token"):
        meta["page_token"] = old["page_token"]
        print("没抓到新的页面 token，保留旧值（可能已过期）。")
    if not meta.get("client_token") and old.get("client_token"):
        meta["client_token"] = old["client_token"]

    state = {"cookies": cookies, "origins": []}
    if meta:
        state["_meta"] = meta
    _write_state(out, state)
    print("当前页面:", (page.get("url") or "")[:100])
    print("已保存登录态:", out, "| cookies:", len(cookies),
          "| 含页面 token:", bool(meta.get("page_token")), "| 含 client_token:", bool(meta.get("client_token")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("site")
    ap.add_argument("login_url", nargs="?", default=None, help="Playwright 模式要打开的登录页 URL")
    ap.add_argument("--cdp", type=int, default=0, help="从已打开的 Chrome 调试端口读登录态（如 9222）")
    args = ap.parse_args()
    out = os.path.join(ROOT, "auth", "states", args.site, "account.json")

    if args.cdp:
        login_from_cdp(args.site, args.cdp, out)
        return
    if not args.login_url:
        ap.error("Playwright 模式需要 login_url；从已打开的 Chrome 读请用 --cdp 端口")
    login_with_playwright(args.site, args.login_url, out)


if __name__ == "__main__":
    main()
