"""站点 B 的反爬适配：请求头、令牌缓存/刷新，以及拦截判断。

令牌先读 auth/states/site_b/token_cache.json；没有或过期就探测一次列表接口，
拿 seed/name/ts 挑战交给 gen_token.generate_token() 生成。
业务 code != 0 视为被拦，带挑战时清缓存，是否重试由 retry_on_block 决定。
"""
import json
import logging
import os
import time

import requests

from job_spider.pools.single import ROOT
from .base import BaseAdapter
from .gen_token import generate_token

logger = logging.getLogger(__name__)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

JOBLIST_URL = "https://www.site-b.example.com/api/search/jobs"
STATE_DIR = os.path.join(ROOT, "auth", "states", "site_b")
TOKEN_CACHE = os.path.join(STATE_DIR, "token_cache.json")
TOKEN_COOKIE = "__stoken"
TOKEN_TTL = 64 * 3600 - 60


def _parse_cookie_header(raw):
    ck = {}
    if isinstance(raw, bytes):
        raw = raw.decode("latin-1", "ignore")
    for kv in (raw or "").split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            ck[k.strip()] = v.strip()
    return ck


def _cookie_header(ck):
    return "; ".join("%s=%s" % (k, v) for k, v in ck.items() if v)


class Adapter(BaseAdapter):
    user_agent = UA

    def __init__(self):
        # 最近一次拦截响应里的 (seed, sname, ts) 挑战
        self._challenge = None
        # 本次运行是否已有请求成功过
        self._saw_success = False

    def headers(self):
        return {
            "accept": "application/json, text/plain, */*",
            "accept-language": "zh-CN,zh;q=0.9",
            "cache-control": "no-cache",
            "pragma": "no-cache",
            "priority": "u=1, i",
            "referer": "https://www.site-b.example.com/jobs",
            "sec-ch-ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin",
            "x-requested-with": "XMLHttpRequest",
        }

    def before_request(self, request):
        ident = request.meta.get("identity") or {}
        meta = ident.get("meta") or {}
        ck = _parse_cookie_header(request.headers.get("Cookie", b""))

        if meta.get("page_token"):
            request.headers.setdefault("token", meta["page_token"])
        if meta.get("trace_id"):
            request.headers.setdefault("trace-id", meta["trace_id"])
        client_token = meta.get("client_token") or ck.get("client_flag")
        if client_token:
            request.headers.setdefault("client-token", client_token)

        try:
            token = self._get_token(request, ck, meta)
        except Exception as e:
            token = None
            logger.warning("[site_b] 生成请求令牌失败: %s: %s", type(e).__name__, e)
        if token:
            ck[TOKEN_COOKIE] = token
            request.headers["Cookie"] = _cookie_header(ck)
            request.meta.setdefault("dont_merge_cookies", True)
        return None

    def is_blocked(self, response):
        if response.status in (403, 429):
            return True
        ctype = response.headers.get(b"Content-Type", b"").decode("latin-1", "ignore")
        if "json" not in ctype.lower():
            return False
        try:
            data = json.loads(response.text)
        except Exception:
            return False
        code = data.get("code")
        if code is None or str(code) == "0":
            return False
        pay = data.get("data") or {}
        if isinstance(pay, dict) and pay.get("seed") and pay.get("name") and pay.get("ts"):
            self._challenge = (str(pay["seed"]), str(pay["name"]), str(pay["ts"]))
            self._remove_cache()
            logger.warning("[site_b] 令牌失效，已清缓存（code=%s message=%s）", code, data.get("message"))
        else:
            self._challenge = None
            logger.warning("[site_b] 接口返回异常 code=%s message=%s", code, data.get("message"))
        return True

    def on_success(self, response):
        self._saw_success = True

    def retry_on_block(self, request, response):
        """第一次被拦且本次运行还没有成功请求时，用挑战里的 seed 重生令牌并重排一次。"""
        challenge, self._challenge = self._challenge, None
        if not challenge or request.meta.get("token_retried"):
            return None
        if self._saw_success:
            logger.warning("[site_b] 本次运行已有请求成功过，这次被拦更像频率/环境风控，不再重新生成令牌")
            return None
        seed, sname, ts = challenge
        try:
            token = generate_token(seed, ts, sname=sname)
        except Exception as e:
            logger.warning("[site_b] 用挑战重新生成令牌失败: %s: %s", type(e).__name__, e)
            return None
        self._save_cache(token, sname, ts)
        logger.info("[site_b] 已用挑战重新生成请求令牌（len=%d），重试一次请求", len(token))
        new_req = request.replace(dont_filter=True)
        for h in ("Cookie", "token", "client-token", "trace-id"):
            new_req.headers.pop(h, None)
        new_req.meta["token_retried"] = True
        new_req.meta["dont_merge_cookies"] = True
        return new_req

    # ---------- 请求令牌缓存 ----------

    def _load_cache(self):
        try:
            with open(TOKEN_CACHE, encoding="utf-8") as f:
                obj = json.load(f)
        except Exception:
            return None
        token = obj.get("token")
        if not token or time.time() >= float(obj.get("expires_at") or 0):
            return None
        return obj

    def _save_cache(self, token, sname, ts):
        os.makedirs(os.path.dirname(TOKEN_CACHE), exist_ok=True)
        now = time.time()
        obj = {
            "token": token,
            "created_at": int(now),
            "expires_at": int(now + TOKEN_TTL),
            "sname": sname,
            "ts": str(ts),
        }
        tmp = TOKEN_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp, TOKEN_CACHE)

    @staticmethod
    def _remove_cache():
        try:
            os.remove(TOKEN_CACHE)
        except OSError:
            pass

    def _get_token(self, request, ck, meta):
        cached = self._load_cache()
        if cached:
            return cached["token"]

        # 不带令牌请求列表接口，拿 seed/name/ts 挑战
        headers = dict(self.headers())
        headers["User-Agent"] = self.user_agent
        for k in ("x-requested-with", "referer"):
            headers.pop(k, None)
        probe_ck = {k: v for k, v in ck.items() if k != TOKEN_COOKIE}
        r = requests.get(
            JOBLIST_URL, headers=headers, cookies=probe_ck,
            params={"_": str(int(time.time() * 1000))}, timeout=15,
        )
        try:
            data = r.json()
        except Exception:
            raise RuntimeError("列表接口 HTTP %s 不是 JSON: %s" % (r.status_code, r.text[:120]))
        pay = data.get("data") or {}
        seed, sname, ts = pay.get("seed"), pay.get("name"), pay.get("ts")
        if not (seed and sname and ts):
            seed = seed or r.cookies.get("__sseed")
            sname = sname or r.cookies.get("__sname")
            ts = ts or r.cookies.get("__sts")
        if not (seed and sname and ts):
            raise RuntimeError(
                "HTTP %s code=%s message=%s，没拿到 seed/name/ts"
                % (r.status_code, data.get("code"), str(data.get("message"))[:80])
            )
        logger.info("[site_b] 拿到挑战 name=%s ts=%s，开始生成请求令牌", sname, ts)
        token = generate_token(seed, ts, sname=sname)
        self._save_cache(token, sname, ts)
        logger.info("[site_b] 请求令牌已生成并缓存（len=%d）", len(token))
        return token
