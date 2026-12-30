"""站点 A 的固定请求头，登录 Cookie 由中间件统一注入。"""
from .base import BaseAdapter

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class Adapter(BaseAdapter):
    user_agent = UA

    def headers(self):
        return {
            "accept": "application/json, text/plain, */*",
            "accept-language": "zh-CN,zh;q=0.9",
            "cache-control": "no-cache",
            "content-type": "application/json",
            "origin": "https://www.site-a.example.com",
            "pragma": "no-cache",
            "priority": "u=1, i",
            "referer": "https://www.site-a.example.com/",
            "sec-ch-ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-site",
            "x-client-business-system": "1",
            "x-client-page-code": "0",
            "x-client-platform": "13",
        }
