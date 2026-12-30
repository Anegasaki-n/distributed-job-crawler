from datetime import datetime

from itemadapter import ItemAdapter

from job_spider.utils.normalize import strip_html

_TEXT_FIELDS = ("job_name", "salary", "responsibility", "company", "province", "detail_url")


class CleanPipeline:
    """去 HTML 标签、压缩空白、补 crawl_time/source。"""

    def process_item(self, item, spider):
        ad = ItemAdapter(item)
        for f in _TEXT_FIELDS:
            if ad.get(f) is not None:
                ad[f] = strip_html(ad[f])
        if not ad.get("crawl_time"):
            ad["crawl_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if not ad.get("source"):
            ad["source"] = getattr(spider, "source", "") or spider.name
        return item
