"""站点 B 的请求令牌生成接口。

实际做法：不带令牌请求一次列表接口，从响应拿到 seed/name/ts 挑战，
在本地无头浏览器里执行站点下发的校验脚本得到令牌。仓库里不放目标脚本和地址，
所以这里只保留接口，调用会抛 NotImplementedError。
"""


def generate_token(seed, ts, sname="", raw=False, timeout=25, allow_download=True):
    raise NotImplementedError("请求令牌生成实现未包含在仓库里")
