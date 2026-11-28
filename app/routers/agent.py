"""AG-UI 入口:受登录保护,未登录在调用模型之前就拒绝。

- set_agent_identity :复用第二天的鉴权 get_auth,凭证无效直接 401;
  同时把登录身份放进事件循环上下文,供 Agent 工具按用户过滤数据。
- authorization_scope_resolver :按用户划分授权范围(快照/会话等资源),
  保证多用户互不干扰。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI

from agent_framework.ag_ui import add_agent_framework_fastapi_endpoint

from app.agent.assistant import get_agent
from app.deps import AuthContext, set_agent_identity


def _agent_scope(ctx: Annotated[AuthContext, Depends(set_agent_identity)]) -> str:
    """把授权范围绑定到"当前这个登录用户",而不是整个应用。"""
    return f"user:{ctx.user_id}"


def register_agent_endpoint(app: FastAPI) -> None:
    add_agent_framework_fastapi_endpoint(
        app=app,
        agent=get_agent(),
        path="/agent",
        dependencies=[Depends(set_agent_identity)],
        authorization_scope_resolver=_agent_scope,
        single_user=False,  # 多用户系统,绝不能声明单用户模式
    )


__all__ = ["register_agent_endpoint"]
