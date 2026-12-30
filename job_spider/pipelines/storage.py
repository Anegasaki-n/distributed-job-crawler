import os
import sqlite3

from itemadapter import ItemAdapter

# 和 schema.sql（MySQL）字段一致
COLUMNS = [
    "job_id", "source", "job_name", "salary",
    "responsibility", "company", "province", "detail_url", "crawl_time",
]
_BATCH = 50


class StoragePipeline:
    """写 SQLite（demo 零依赖），job_id 主键 upsert；上 MySQL 时替换 SQL 即可。"""

    def __init__(self, db_path):
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                job_name TEXT NOT NULL,
                salary TEXT,
                responsibility TEXT,
                company TEXT,
                province TEXT,
                detail_url TEXT NOT NULL,
                crawl_time TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        self.conn.commit()
        self.count = 0

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings.get("JOBS_DB", "data/jobs.db"))

    def process_item(self, item, spider):
        ad = ItemAdapter(item)
        row = [ad.get(c) for c in COLUMNS]
        sql = (
            "INSERT INTO jobs (%s) VALUES (%s) "
            "ON CONFLICT(job_id) DO UPDATE SET %s, updated_at=CURRENT_TIMESTAMP"
            % (
                ",".join(COLUMNS),
                ",".join("?" * len(COLUMNS)),
                ",".join("%s=excluded.%s" % (c, c) for c in COLUMNS if c != "job_id"),
            )
        )
        self.conn.execute(sql, row)
        self.count += 1
        if self.count % _BATCH == 0:
            self.conn.commit()
        return item

    def close_spider(self, spider):
        self.conn.commit()
        total = self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        spider.logger.info("入库 %d 条（jobs 表总 %d 条）", self.count, total)
        self.conn.close()
