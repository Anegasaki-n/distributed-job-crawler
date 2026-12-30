"""站点反爬适配器基类。每个站点写一个 job_spider/anti_bot/<site>.py，类名固定 Adapter。

headers() 返回站点固定头；before_request() 在发请求前原地修改 request；
is_blocked() 判断响应是否被风控；retry_on_block() 返回新的 Request 表示重排一次；
on_success() 在正常响应时回调。

before_request() 里不要 return request，Scrapy 会把它当成新请求重新排队。
改 body 用 request._set_body(bytes)，并同步 Content-Length。
"""


class BaseAdapter:
    user_agent = None

    def headers(self):
        return {}

    def before_request(self, request):
        return None

    def is_blocked(self, response):
        return response.status in (403, 429)

    def retry_on_block(self, request, response):
        return None

    def on_success(self, response):
        pass
