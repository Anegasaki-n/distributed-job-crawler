"""按站点加载反爬适配器：job_spider/anti_bot/<site>.py 里的 Adapter；没有就返回 BaseAdapter。"""
from importlib import import_module

from .base import BaseAdapter

_cache = {}


def get_adapter(site):
    if site in _cache:
        return _cache[site]
    try:
        mod = import_module("job_spider.anti_bot.%s" % site)
        adapter = mod.Adapter()
    except (ImportError, AttributeError):
        adapter = BaseAdapter()
    _cache[site] = adapter
    return adapter
