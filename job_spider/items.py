import scrapy


class JobItem(scrapy.Item):
    # 项目只要这几个字段
    job_id = scrapy.Field()         # 主键：source-原生ID（如 site_a-1001）
    source = scrapy.Field()         # 数据来源：site_a / site_b
    job_name = scrapy.Field()       # 岗位名
    salary = scrapy.Field()         # 薪资（原文）
    responsibility = scrapy.Field() # 岗位职责/要求
    company = scrapy.Field()        # 公司全名
    province = scrapy.Field()       # 省
    detail_url = scrapy.Field()     # 详情链接
    crawl_time = scrapy.Field()     # 采集时间
