import os
import sqlite3
from datetime import datetime

from itemadapter import ItemAdapter

# 和 schema.sql 字段一致
COLUMNS = [
    "job_id", "source", "job_name", "salary",
    "responsibility", "company", "province", "detail_url", "crawl_time",
]
_UPSERT_SQL = (
    "INSERT INTO jobs (%s) VALUES (%s) "
    "ON DUPLICATE KEY UPDATE %s, updated_at=CURRENT_TIMESTAMP"
    % (
        ",".join(COLUMNS),
        ",".join(["%s"] * len(COLUMNS)),
        ",".join("%s=VALUES(%s)" % (c, c) for c in COLUMNS if c != "job_id"),
    )
)


class StorageMySQLPipeline:
    """写 MySQL jobs 表，按 job_id 幂等 upsert。每条立即 commit，成功后再写入 seen.db。"""

    def __init__(self, db_config, dedupe_db="data/seen.db"):
        self.db_config = db_config or {}
        self.dedupe_db = dedupe_db
        self.conn = None
        self.cursor = None
        self.seen_conn = None
        self.count = 0

    @classmethod
    def from_crawler(cls, crawler):
        return cls(
            crawler.settings.get("MYSQL_CONFIG"),
            crawler.settings.get("DEDUPE_DB", "data/seen.db"),
        )

    def open_spider(self, spider):
        import pymysql

        self.conn = pymysql.connect(**self.db_config)
        self.cursor = self.conn.cursor()
        self.cursor.execute("SHOW TABLES LIKE 'jobs'")
        if not self.cursor.fetchone():
            raise RuntimeError("库里没有 jobs 表，先执行 schema.sql")

        # 复用 DedupePipeline 的 seen.db
        os.makedirs(os.path.dirname(os.path.abspath(self.dedupe_db)), exist_ok=True)
        self.seen_conn = sqlite3.connect(self.dedupe_db)
        self.seen_conn.execute(
            "CREATE TABLE IF NOT EXISTS seen ("
            " job_id TEXT PRIMARY KEY,"
            " created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        self.seen_conn.commit()

    def process_item(self, item, spider):
        ad = ItemAdapter(item)
        if not ad.get("crawl_time"):
            ad["crawl_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.cursor.execute(_UPSERT_SQL, [ad.get(c) for c in COLUMNS])
        self.conn.commit()
        self.seen_conn.execute("INSERT OR IGNORE INTO seen (job_id) VALUES (?)", (ad.get("job_id"),))
        self.seen_conn.commit()
        self.count += 1
        return item

    def close_spider(self, spider):
        try:
            if self.cursor is not None:
                self.cursor.execute("SELECT COUNT(*) FROM jobs")
                total = self.cursor.fetchone()[0]
                spider.logger.info("入库 %d 条（jobs 表总 %d 条）", self.count, total)
        finally:
            if self.cursor is not None:
                self.cursor.close()
            if self.conn is not None:
                self.conn.close()
            if self.seen_conn is not None:
                self.seen_conn.close()
