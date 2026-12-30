"""身份抽象：一个 Identity = 账号 + 登录态 + 代理 + 指纹 + 行为画像。

演示环境是单账号直连（pools/single.py）；以后扩多账号，实现同样的 lease/release 接口即可。
"""
from dataclasses import dataclass, field
from typing import Dict, Optional


class AuthError(Exception):
    """登录态缺失/失效"""


@dataclass
class Identity:
    site: str
    account_id: str = "single"
    cookies: Dict[str, str] = field(default_factory=dict)
    meta: Dict[str, str] = field(default_factory=dict)   # 页面级参数（如页面 token、trace 等）
    proxy: Optional[str] = None
    profile: str = "win-chrome"
    behavior: str = "desktop-normal"
    status: str = "valid"
    score: float = 1.0
