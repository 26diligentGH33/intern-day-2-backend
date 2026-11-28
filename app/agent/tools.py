"""Agent 可用的后端工具。全部只读,且强制按当前登录用户过滤。

新增工具时必须遵守两条:
1. 只允许查询(SELECT),不得有任何写操作;
2. SQL 必须带 user_id 条件,值只能取 current_user_id,不接受模型传入。
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from pydantic import Field

from app.agent.context import current_user_id
from app.db import db_session


def _query_rows(sql: str, user_id: int) -> list:
    """把阻塞的 sqlite 查询放进线程跑,避免卡住事件循环。"""
    with db_session() as conn:
        return conn.execute(sql, (user_id,)).fetchall()


async def list_my_todos(
    only_pending: Annotated[bool, Field(description="只列未完成的待办,默认 true")] = True,
) -> str:
    """查询当前登录用户自己的待办清单。只读,不能修改任何数据。

    声明为 async:同步工具会被 MAF 派发到线程池执行,实测登录身份
    (contextvars)传不进那条线程;async 工具在事件循环里直接执行,
    身份一定可见。
    """

    user_id = current_user_id.get()
    if user_id is None:
        # 理论上不会发生:接口层已校验登录。这是最后一道保险。
        return "错误:没有已登录用户,无法查询。"

    sql = "SELECT title, done FROM todos WHERE user_id = ?"
    if only_pending:
        sql += " AND done = 0"
    sql += " ORDER BY id"

    print(f"[tool] list_my_todos user_id={user_id} only_pending={only_pending}", flush=True)

    rows = await asyncio.to_thread(_query_rows, sql, user_id)

    if not rows:
        return "当前没有待办。" if only_pending else "当前没有任何待办记录。"

    lines = [f"{'[x]' if r['done'] else '[ ]'} {r['title']}" for r in rows]
    return f"你共有 {len(rows)} 条{'未完成' if only_pending else ''}待办:\n" + "\n".join(lines)


__all__ = ["list_my_todos"]
