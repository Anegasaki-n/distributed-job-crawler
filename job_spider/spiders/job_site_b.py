import os
import shutil
import tempfile
import time
from urllib.parse import quote, urlencode

import scrapy

from job_spider.items import JobItem
from job_spider.pools.single import ROOT
from job_spider.spiders.base import BaseJobSpider
from job_spider.utils.regions import to_province


def _ascii_ca_bundle():
    """Windows 下的 libcurl 打不开中文路径的 cacert.pem（curl 77），复制一份到英文目录。"""
    import certifi

    src = certifi.where()
    candidates = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, "job_spider", "cacert.pem"))
    candidates.append(os.path.join(tempfile.gettempdir(), "job_spider", "cacert.pem"))
    candidates.append(os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "ProgramData", "job_spider", "cacert.pem"))
    dst = next((c for c in candidates if c.isascii()), candidates[-1])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if (not os.path.exists(dst)) or os.path.getsize(dst) != os.path.getsize(src):
        shutil.copyfile(src, dst)
    return dst.replace("\\", "/")


class SiteBSpider(BaseJobSpider):
    """站点 B：先请求搜索列表，再逐条请求详情。

    详情接口风控很紧，默认 1 页、最多 3 个详情，固定 22 秒间隔，两次运行之间冷却 30 分钟。
    带 meta["impersonate"] 的请求交给 scrapy-impersonate（curl_cffi），走 Chrome 的 TLS/HTTP2 指纹。
    """

    name = "job_site_b"
    source = "site_b"
    LAST_RUN_FILE = os.path.join(ROOT, "auth", "states", "site_b", "last_run.txt")

    custom_settings = {
        "RANDOMIZE_DOWNLOAD_DELAY": False,
        "DOWNLOAD_HANDLERS": {
            "http": "scrapy_impersonate.ImpersonateDownloadHandler",
            "https": "scrapy_impersonate.ImpersonateDownloadHandler",
        },
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        mi = kwargs.get("max_items")
        if mi in (None, ""):
            mi = self.cfg.get("max_items") or 0
        self.max_items = int(mi)
        self._detail_requests = 0
        self.impersonate = self.cfg.get("impersonate") or "chrome131"
        self._impersonate_args = {"verify": _ascii_ca_bundle()}
        cd = kwargs.get("cooldown")
        if cd in (None, ""):
            cd = self.cfg.get("cooldown") or 0
        self.cooldown = int(cd)
        self.force = str(kwargs.get("force", "")).lower() in ("1", "true", "yes")
        self._web_base = self.cfg.get("web_base", "https://www.site-b.example.com").rstrip("/")
        self._referer = "%s/jobs?city=%s&query=%s" % (
            self._web_base,
            self.cfg.get("city_code", "1001"),
            quote(self.cfg.get("keyword", "Python"), safe=""),
        )

    def _last_run(self):
        try:
            with open(self.LAST_RUN_FILE, encoding="utf-8") as f:
                return float(f.read().strip() or 0)
        except Exception:
            return 0.0

    def _touch_last_run(self):
        os.makedirs(os.path.dirname(self.LAST_RUN_FILE), exist_ok=True)
        with open(self.LAST_RUN_FILE, "w", encoding="utf-8") as f:
            f.write(str(int(time.time())))

    def start_requests(self):
        if self.cooldown and not self.force:
            wait = self.cooldown - (time.time() - self._last_run())
            if wait > 0:
                self.logger.warning(
                    "站点 B 冷却中：距上次运行不足 %d 秒，还需等 %.0f 秒；确认要跑加 -a force=1",
                    self.cooldown, wait,
                )
                return
        if self.cooldown:
            self._touch_last_run()
        api = self.cfg["api"]
        for page in range(1, self.max_pages + 1):
            form = {
                "scene": "1",
                "query": self.cfg.get("keyword", "Python"),
                "city": self.cfg.get("city_code", "1001"),
                "page": str(page),
                "pageSize": str(self.cfg.get("page_size", 15)),
                "jobType": "",
                "salary": "",
                "experience": "",
                "degree": "",
                "industry": "",
                "scale": "",
            }
            url = api + "?_=" + str(int(time.time() * 1000))
            yield scrapy.Request(
                url, method="POST", body=urlencode(form),
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Referer": self._referer,
                },
                callback=self.parse_list,
                meta={"page": page, "impersonate": self.impersonate,
                      "impersonate_args": self._impersonate_args},
                dont_filter=True,
            )

    def parse_list(self, response):
        data = self.json_data(response)
        if str(data.get("code")) != "0":
            self.logger.warning("列表返回异常 code=%s message=%s", data.get("code"), data.get("message"))
            return
        jobs = ((data.get("data") or {}).get("jobs")) or []
        self.logger.info("第 %s 页，%d 条", response.meta.get("page"), len(jobs))
        detail_api = self.cfg["detail_api"]
        for j in jobs:
            if self.max_items and self._detail_requests >= self.max_items:
                self.logger.info("到达 max_items=%d，停止发详情请求", self.max_items)
                break
            self._detail_requests += 1
            params = {
                "security_id": j.get("security_id", ""),
                "list_id": j.get("list_id", ""),
                "_": str(int(time.time() * 1000)),
            }
            yield scrapy.Request(
                detail_api + "?" + urlencode(params),
                callback=self.parse_detail,
                meta={"job": {k: j.get(k) for k in (
                    "job_name", "salary", "city", "company", "job_id",
                    "experience", "degree", "skills", "tags")},
                    "impersonate": self.impersonate,
                    "impersonate_args": self._impersonate_args},
                headers={"Referer": self._referer},
                dont_filter=True,
            )

    def parse_detail(self, response):
        j = response.meta.get("job") or {}
        try:
            data = self.json_data(response)
        except Exception:
            data = {}
        if str(data.get("code")) != "0":
            self.logger.warning("详情返回异常 code=%s message=%s job=%s",
                                data.get("code"), data.get("message"), j.get("job_name"))
            return
        zp = data.get("data") or {}
        info = zp.get("job") or {}
        brand = zp.get("brand") or {}
        if not info:
            self.logger.warning("detail 无 job 字段，data keys=%s", list(zp.keys())[:10])
        yield self.make_item(j, info, brand)

    @staticmethod
    def _requirements(j):
        """列表里的岗位要求拼成文本；详情没有职责原文时兜底。"""
        parts = []
        exp = str(j.get("experience") or "").strip()
        deg = str(j.get("degree") or "").strip()
        if exp:
            parts.append("经验：%s" % exp)
        if deg:
            parts.append("学历：%s" % deg)
        skills = [str(s).strip() for s in (j.get("skills") or []) if str(s).strip()]
        if skills:
            parts.append("技能：%s" % "、".join(skills))
        labels = [
            str(x).strip() for x in (j.get("tags") or [])
            if str(x).strip() and str(x).strip() not in (exp, deg)
        ]
        if labels:
            parts.append("标签：%s" % "、".join(labels))
        return "；".join(parts)

    def make_item(self, j, info, brand):
        info = info or {}
        brand = brand or {}
        desc = info.get("description") or self._requirements(j)
        company = (brand.get("company_name") or brand.get("brand_name")
                   or info.get("company_name") or info.get("brand_name") or j.get("company") or "")
        city = info.get("city") or j.get("city") or ""
        job_name = info.get("job_name") or j.get("job_name") or ""
        salary = info.get("salary") or j.get("salary") or ""
        encrypt_job_id = j.get("job_id") or info.get("job_id") or ""
        detail_url = ("%s/job/%s.html" % (self._web_base, encrypt_job_id)) if encrypt_job_id else ""
        return JobItem(
            job_id=self.make_job_id(encrypt_job_id),
            source=self.source,
            job_name=job_name,
            salary=salary,
            responsibility=desc,
            company=company,
            province=to_province(city),
            detail_url=detail_url,
        )
