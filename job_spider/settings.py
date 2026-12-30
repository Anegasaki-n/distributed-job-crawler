"""Scrapy 配置（单机 / 单账号演示模式）。"""
import os

BOT_NAME = "job_spider"
SPIDER_MODULES = ["job_spider.spiders"]
NEWSPIDER_MODULE = "job_spider.spiders"

# 爬取节制
ROBOTSTXT_OBEY = False
# 全局串行，只允许 1 个在途请求。之前是 4 时，engine 会预取多个请求进 downloader 队列，
# 被拦后调 close_spider，排队的请求还会继续发出去。
CONCURRENT_REQUESTS = 1
CONCURRENT_REQUESTS_PER_DOMAIN = 1
DOWNLOAD_DELAY = 3.0
RANDOMIZE_DOWNLOAD_DELAY = True

# Cookie 由 SessionMiddleware 从登录态注入
COOKIES_ENABLED = True
TELNETCONSOLE_ENABLED = False

# 403/429/验证码不重试，交给 SessionMiddleware 记录
RETRY_ENABLED = True
RETRY_TIMES = 2
RETRY_HTTP_CODES = [408, 500, 502, 503, 504, 522, 524]

AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 2.0
AUTOTHROTTLE_MAX_DELAY = 30.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 1.5

# 身份来源：单账号读 auth/states/<site>/account.json
SESSION_PROVIDER = "job_spider.pools.single.SingleSessionProvider"

DOWNLOADER_MIDDLEWARES = {
    "job_spider.middlewares.session.SessionMiddleware": 400,
}

ITEM_PIPELINES = {
    "job_spider.pipelines.clean.CleanPipeline": 100,
    "job_spider.pipelines.dedupe.DedupePipeline": 300,
    "job_spider.pipelines.storage_mysql.StorageMySQLPipeline": 400,
}

# MySQL 入库配置，全部从环境变量读（不要把真实账号密码写进仓库）：
#   JOB_DB_HOST / JOB_DB_PORT / JOB_DB_USER / JOB_DB_PASSWORD / JOB_DB_NAME
MYSQL_CONFIG = {
    "host": os.environ.get("JOB_DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("JOB_DB_PORT", "3306")),
    "user": os.environ.get("JOB_DB_USER", "root"),
    "password": os.environ.get("JOB_DB_PASSWORD", ""),
    "database": os.environ.get("JOB_DB_NAME", "jobs"),
    "charset": "utf8mb4",
}

EXTENSIONS = {
    "job_spider.extensions.health.HealthExtension": 500,
}

DEDUPE_DB = "data/seen.db"
JOBS_DB = "data/jobs.db"

LOG_LEVEL = "INFO"
REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
FEED_EXPORT_ENCODING = "utf-8"
