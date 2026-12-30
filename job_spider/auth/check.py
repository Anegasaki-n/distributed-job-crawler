"""巡检登录态：用保存的 cookie 访问 check_url，看是否还登录着。

用法（在项目根目录）：
    python -m job_spider.auth.check            # 检查所有已配置站点
    python -m job_spider.auth.check site_a     # 只查某个

注意：如果站点风控严格，普通 requests 可能被拦（403/验证码），
这时把 check_url 换成一个轻量的登录接口，或改用浏览器巡检。
"""
import json
import os
import sys

import requests

from job_spider.pools.single import ROOT
from job_spider.site_config import SITES

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def load_cookies(site):
    p = os.path.join(ROOT, "auth", "states", site, "account.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        state = json.load(f)
    return {c["name"]: c["value"] for c in state.get("cookies") or []}


def check_site(site):
    cfg = SITES.get(site)
    if not cfg:
        return False, "site_config 里没有这个站"
    cookies = load_cookies(site)
    if not cookies:
        return False, "没有登录态文件 %s" % os.path.join("auth", "states", site, "account.json")
    url = cfg.get("check_url") or cfg["start_urls"][0]
    try:
        r = requests.get(url, headers=HEADERS, cookies=cookies, timeout=15)
    except Exception as e:
        return False, "请求失败: %s" % e
    if r.status_code in (401, 403, 429):
        return False, "HTTP %d（被拦截或未登录）" % r.status_code
    marker = cfg.get("check_marker") or ""
    if marker and marker not in r.text:
        return False, "HTTP %d 但没看到登录标记 %r（可能跳登录页了）" % (r.status_code, marker)
    return True, "HTTP %d len=%d" % (r.status_code, len(r.text))


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sites = sys.argv[1:] or list(SITES.keys())
    for s in sites:
        ok, msg = check_site(s)
        print("%-8s %s  %s" % (s, "OK  " if ok else "FAIL", msg))


if __name__ == "__main__":
    main()
