"""单账号模式：每个站一份 Playwright storage_state，存在 auth/states/<site>/account.json。"""
import json
import os

from .base import AuthError, Identity

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class SingleSessionProvider:
    def __init__(self, state_dir=None):
        self.state_dir = state_dir or os.path.join(ROOT, "auth", "states")

    def state_path(self, site):
        return os.path.join(self.state_dir, site, "account.json")

    def lease(self, site):
        p = self.state_path(site)
        if not os.path.exists(p):
            raise AuthError(
                "缺少登录态 %s，先跑: python -m job_spider.auth.login %s <登录页URL>" % (p, site)
            )
        with open(p, encoding="utf-8") as f:
            state = json.load(f)
        cookies = {c["name"]: c["value"] for c in state.get("cookies") or []}
        if not cookies:
            raise AuthError("登录态文件里没有 cookie: %s" % p)
        meta = {k: str(v) for k, v in (state.get("_meta") or {}).items() if v}
        return Identity(site=site, account_id="single", cookies=cookies, meta=meta)

    def release(self, identity, ok=True, reason=""):
        # 单账号没有池子可还；接入多账号池后在这里做健康分/冷却
        pass
