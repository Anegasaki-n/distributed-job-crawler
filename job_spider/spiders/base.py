import hashlib
import json

import scrapy

from job_spider.site_config import SITES


class BaseJobSpider(scrapy.Spider):
    """公共基类：读 site_config、限制页数、生成 job_id。"""

    source = ""

    @classmethod
    def update_settings(cls, settings):
        """site_config 里的 delay 生效（每个 spider 自己的请求间隔）。"""
        super().update_settings(settings)
        cfg = SITES.get(cls.source or cls.name) or {}
        if cfg.get("delay"):
            settings.set("DOWNLOAD_DELAY", float(cfg["delay"]), priority="spider")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        key = self.source or self.name
        self.cfg = SITES.get(key, {})
        domain = self.cfg.get("domain", "")
        if domain:
            self.allowed_domains = [domain]
        # 命令行可覆盖: scrapy crawl job_site_b -a max_pages=2
        self.max_pages = int(kwargs.get("max_pages") or self.cfg.get("max_pages") or 2)

    def make_job_id(self, native_id=None, **parts):
        src = self.source or self.name
        if native_id:
            return "%s-%s" % (src, str(native_id).strip())
        raw = "|".join(str(parts.get(k, "")) for k in ("company", "job_name", "province", "detail_url"))
        return "%s-%s" % (src, hashlib.md5(raw.encode("utf-8")).hexdigest()[:16])

    @staticmethod
    def json_data(response):
        # 有些接口返回的 JSON 里带未转义换行，json.loads 会报错，用 strict=False
        try:
            return response.json()
        except Exception:
            return json.loads(response.text, strict=False)

