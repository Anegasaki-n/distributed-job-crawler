import json
import random
import uuid
from urllib.parse import urlencode

import scrapy

from job_spider.items import JobItem
from job_spider.spiders.base import BaseJobSpider
from job_spider.utils.regions import to_province


class SiteASpider(BaseJobSpider):
    """站点 A：POST JSON 搜索接口。登录态走 Cookie，列表自带职责和公司，不用再请求详情。"""

    name = "job_site_a"
    source = "site_a"

    def start_requests(self):
        api = self.cfg["api"]
        for page in range(1, self.max_pages + 1):
            params = {
                "platform": "13",
                "version": "0.0.0",
                "_v": "%.8f" % random.random(),
            }
            body = {
                "keyword": self.cfg.get("keyword", "Python"),
                "city": str(self.cfg.get("city_code", "1001")),
                "order": 0,
                "actionid": str(uuid.uuid4()),
                "pageSize": int(self.cfg.get("page_size", 20)),
                "pageIndex": page,
                "anonymous": 0,
                "clickFilterBlackCompany": False,
                "platform": 13,
                "version": "0.0.0",
                "sortType": "DEFAULT",
            }
            yield scrapy.Request(
                api + "?" + urlencode(params), method="POST",
                body=json.dumps(body, ensure_ascii=False),
                headers={"Content-Type": "application/json"},
                callback=self.parse, meta={"page": page, "actionid": body["actionid"]},
                dont_filter=True,
            )

    def parse(self, response):
        data = self.json_data(response)
        items = ((data.get("data") or {}).get("list")) or []
        self.logger.info("第 %s 页，%d 条", response.meta.get("page"), len(items))
        for it in items:
            yield self.make_item(it)

    def make_item(self, it):
        return JobItem(
            job_id=self.make_job_id(it.get("job_id")),
            source=self.source,
            job_name=it.get("title", ""),
            salary=it.get("salary", ""),
            responsibility=it.get("description", ""),
            company=it.get("company", ""),
            province=to_province(it.get("city", "")),
            detail_url=it.get("url", ""),
        )
