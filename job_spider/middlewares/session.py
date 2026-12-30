import logging

from scrapy.exceptions import IgnoreRequest
from scrapy.utils.misc import load_object

from job_spider.anti_bot import get_adapter
from job_spider.pools.base import Identity

logger = logging.getLogger(__name__)


class SessionMiddleware:
    """从 SessionProvider 租一个身份，把 cookie / headers 注入请求；响应回来反馈是否被拦。"""

    def __init__(self, provider):
        self.provider = provider
        # 本次运行每个站被拦的次数（不跨进程持久化）
        self._blocked_total = {}
        # 已经触发过停爬虫的站，避免在关闭过程中重复调用 close_spider
        self._stopped = set()

    @classmethod
    def from_crawler(cls, crawler):
        path = crawler.settings.get(
            "SESSION_PROVIDER", "job_spider.pools.single.SingleSessionProvider"
        )
        return cls(load_object(path)())

    def process_request(self, request, spider):
        # 取值顺序必须是 source：spider 名是 job_site_a，但适配器/登录态目录用的是 site_a
        site = getattr(spider, "site", None) or getattr(spider, "source", None) or spider.name
        adapter = get_adapter(site)
        identity = self.provider.lease(site)

        request.meta["identity"] = {
            "site": site,
            "account_id": identity.account_id,
            "meta": identity.meta or {},
        }
        if identity.cookies:
            cookie_str = "; ".join("%s=%s" % (k, v) for k, v in identity.cookies.items())
            request.headers["Cookie"] = cookie_str
            request.meta["dont_merge_cookies"] = True
        if adapter.user_agent:
            request.headers.setdefault("User-Agent", adapter.user_agent)
        for k, v in (adapter.headers() or {}).items():
            request.headers.setdefault(k, v)

        # 必须返回 None；适配器只原地改 request，返回 Request 会被 Scrapy 重新排队导致死循环。
        adapter.before_request(request)
        return None

    def process_response(self, request, response, spider):
        ident = request.meta.get("identity")
        if not ident:
            return response
        site = ident["site"]
        adapter = get_adapter(site)
        blocked = adapter.is_blocked(response)
        self.provider.release(
            Identity(site=site, account_id=ident.get("account_id", "single")),
            ok=not blocked,
            reason="status=%d" % response.status,
        )
        stats = getattr(getattr(spider, "crawler", None), "stats", None)
        if not blocked:
            # 成功响应通知适配器（站点 B 用来区分“令牌失效”和“被频率风控”）
            on_success = getattr(adapter, "on_success", None)
            if on_success is not None:
                on_success(response)
            return response

        total = self._blocked_total.get(site, 0) + 1
        self._blocked_total[site] = total
        logger.warning("[blocked] %s %s status=%s（本次运行第 %d 次）",
                       site, response.url[:120], response.status, total)
        if stats is not None:
            stats.inc_value("blocked/%s" % site)

        # 只在本次运行第一次被拦时，让适配器尝试从响应里救（如站点 B 的 seed 挑战重生成令牌重试一次）
        retry = getattr(adapter, "retry_on_block", None)
        new_req = retry(request, response) if (total == 1 and retry is not None) else None
        if new_req is not None:
            if stats is not None:
                stats.inc_value("blocked/%s/retried" % site)
            return new_req

        # 救不回来就停掉整个爬虫，别让队列里剩下的请求继续打已被风控的站点
        self._stop_spider(spider, site, "blocked_%s" % site)
        # 被拦的页面不交给 parse，免得把风控页当成正常数据解析（0 条还以为是空结果）
        raise IgnoreRequest("blocked: %s status=%s" % (response.url[:120], response.status))

    def _stop_spider(self, spider, site, reason):
        if site in self._stopped:
            return
        self._stopped.add(site)
        crawler = getattr(spider, "crawler", None)
        engine = getattr(crawler, "engine", None)
        if engine is None:
            return
        try:
            engine.close_spider(spider, reason=reason)
        except Exception:
            logger.exception("关闭爬虫失败")

    def process_exception(self, request, exception, spider):
        ident = request.meta.get("identity")
        if ident:
            self.provider.release(
                Identity(site=ident["site"], account_id=ident.get("account_id", "single")),
                ok=False,
                reason=str(exception),
            )
        return None
