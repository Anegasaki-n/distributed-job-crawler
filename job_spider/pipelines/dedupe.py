import os
import sqlite3

from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem


class DedupePipeline:
    """按 job_id 去重：命中本地 SQLite seen 表就丢弃。

    seen 的写入不在这里做，在 StorageMySQLPipeline commit 成功之后，避免库里没写进去却被标记已见。
    """

    def __init__(self, db_path):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS seen ("
            " job_id TEXT PRIMARY KEY,"
            " created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        self.conn.commit()
        self.dups = 0

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings.get("DEDUPE_DB", "data/seen.db"))

    def process_item(self, item, spider):
        ad = ItemAdapter(item)
        jid = ad.get("job_id")
        if not jid:
            raise DropItem("job_id 为空: %s" % ad.get("detail_url"))
        row = self.conn.execute("SELECT 1 FROM seen WHERE job_id = ?", (jid,)).fetchone()
        if row:
            self.dups += 1
            raise DropItem("重复: %s" % jid)
        return item

    def close_spider(self, spider):
        if self.dups:
            spider.logger.info("去重丢弃 %d 条", self.dups)
        self.conn.close()
