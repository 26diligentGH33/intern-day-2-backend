"""把当前登录用户放进请求上下文,供工具读取。

原则:用户身份只能来自后端校验过的令牌(见 app/deps.py::get_auth),
绝不允许来自模型或浏览器传来的 user_id。工具函数拿不到 FastAPI 的
Depends 结果,所以用 contextvars 在同一请求的处理链路里传值。
"""

from __future__ import annotations

from contextvars import ContextVar

current_user_id: ContextVar[int | None] = ContextVar("current_user_id", default=None)
current_username: ContextVar[str | None] = ContextVar("current_username", default=None)

__all__ = ["current_user_id", "current_username"]
