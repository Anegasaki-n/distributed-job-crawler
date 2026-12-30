"""两个站点的配置。域名和接口路径都是占位，实际部署时换成自己的配置。"""

SITES = {
    "site_a": {
        "source": "site_a",
        "spider": "job_site_a",
        "domain": "www.site-a.example.com",
        "web_base": "https://www.site-a.example.com",
        "api": "https://api.site-a.example.com/v1/jobs/search",
        "keyword": "Python",
        "city_code": "1001",
        "max_pages": 2,
        "page_size": 20,
        "delay": 3.0,
        "check_url": "https://www.site-a.example.com/",
        "login_url": "https://www.site-a.example.com/login",
    },
    "site_b": {
        "source": "site_b",
        "spider": "job_site_b",
        "domain": "www.site-b.example.com",
        "web_base": "https://www.site-b.example.com",
        "api": "https://www.site-b.example.com/api/search/jobs",
        "detail_api": "https://www.site-b.example.com/api/job/detail",
        "keyword": "Python",
        "city_code": "1001",
        # 站点 B 详情接口风控很紧：默认 1 页、最多 3 个详情，两次运行之间冷却 30 分钟
        "max_pages": 1,
        "max_items": 3,
        "page_size": 15,
        # 用 scrapy-impersonate（curl_cffi）走 Chrome 的 TLS/HTTP2 指纹
        "impersonate": "chrome131",
        "delay": 22.0,                 # 固定 22 秒（关随机抖动），任意 60 秒最多 3 个请求
        "cooldown": 1800,              # 秒；-a force=1 忽略
        "check_url": "https://www.site-b.example.com/",
        "login_url": "https://www.site-b.example.com/login",
    },
}
