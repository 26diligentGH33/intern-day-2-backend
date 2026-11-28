"""定义第三天要交付的 Agent:个人任务助手。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from agent_framework import Agent

from app.agent.model_client import build_model_client
from app.agent.tools import list_my_todos

INSTRUCTIONS_PATH = Path(__file__).parent / "instructions.md"


@lru_cache(maxsize=1)
def get_agent() -> Agent:
    """进程内单例。模型配置只从环境变量读,代码里不出现访问键。

    注意:Agent 本身是无状态的多轮入口 —— 每轮对话的历史由客户端在
    AG-UI 请求的 messages 里带回(见前端 chat.ts),后端不落库、不串用户。
    """
    return Agent(
        name="task_assistant",
        description="查询当前登录用户待办的个人任务助手(只读)",
        instructions=INSTRUCTIONS_PATH.read_text(encoding="utf-8"),
        client=build_model_client(),
        tools=[list_my_todos],
    )


__all__ = ["get_agent"]
