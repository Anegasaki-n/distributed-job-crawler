import logging

from scrapy import signals
from twisted.internet import task

logger = logging.getLogger(__name__)


class HealthExtension:
    """每 30 秒打一行运行状态，方便看成功率/被拦/重试。"""

    interval = 30

    def __init__(self, crawler):
        self.crawler = crawler
        self.stats = crawler.stats
        self.loop = None

    @classmethod
    def from_crawler(cls, crawler):
        ext = cls(crawler)
        crawler.signals.connect(ext.spider_opened, signal=signals.spider_opened)
        crawler.signals.connect(ext.spider_closed, signal=signals.spider_closed)
        return ext

    def spider_opened(self, spider):
        self.loop = task.LoopingCall(self._log)
        self.loop.start(self.interval, now=False)

    def spider_closed(self, spider):
        if self.loop and self.loop.running:
            self.loop.stop()

    def _log(self):
        s = self.stats.get_stats()
        blocked = (
            s.get("downloader/response_status_count/403", 0)
            + s.get("downloader/response_status_count/429", 0)
        )
        logger.info(
            "[health] req=%s resp=%s items=%s blocked=%s retry=%s",
            s.get("downloader/request_count", 0),
            s.get("downloader/response_count", 0),
            s.get("item_scraped_count", 0),
            blocked,
            s.get("retry/count", 0),
        )
