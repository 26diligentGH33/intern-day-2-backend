"""按云 LLM 的要求构造模型客户端。

两个必须注意的坑,都是实测踩出来的:

1. 云端用 ``x-wb-webapp-access-key`` 请求头识别应用;一旦看到 ``Authorization``
   头,就按"会话令牌"去校验,直接 401 invalid_grant。而 OpenAI SDK 只要给了
   api_key 就会自动加 ``Authorization: Bearer`` —— 所以用 httpx 请求钩子在
   发出前把该头删掉。这是整个接入里最反直觉的一步。
2. 云端只支持流式响应,不带 ``"stream": true`` 会报 request_invalid_parameter,
   所以 Agent 运行必须走流式路径(agent.run(stream=True))。

所有配置只从环境变量读(见 .env.agent),代码里不出现访问键。
"""

from __future__ import annotations

import os

import httpx
from openai import AsyncOpenAI

from agent_framework.openai import OpenAIChatCompletionClient


async def _strip_auth(request: httpx.Request) -> None:
    """发出前物理删除 Authorization 头(云端见到它就拒绝)。

    注意必须是 async 函数:httpx 异步客户端对钩子执行 `await hook(request)`。
    """
    if "authorization" in request.headers:
        del request.headers["authorization"]


def build_model_client() -> OpenAIChatCompletionClient:
    base_url = os.environ.get("AGENT_MODEL_BASE_URL")
    model = os.environ.get("AGENT_MODEL_NAME")
    access_key = os.environ.get("AGENT_MODEL_ACCESS_KEY")

    missing = [name for name, value in (("AGENT_MODEL_BASE_URL", base_url), ("AGENT_MODEL_NAME", model), ("AGENT_MODEL_ACCESS_KEY", access_key)) if not value]
    if missing:
        raise RuntimeError(
            "缺少 Agent 模型配置环境变量: " + ", ".join(missing)
            + "。请检查 .env.agent 是否存在并被加载(参考 start.sh)。"
        )

    aclient = AsyncOpenAI(
        base_url=base_url,
        api_key="not-used",  # 云端不校验这个值,真正生效的是下面的请求头
        http_client=httpx.AsyncClient(event_hooks={"request": [_strip_auth]}),
        default_headers={"x-wb-webapp-access-key": access_key},
    )
    return OpenAIChatCompletionClient(model=model, async_client=aclient)


__all__ = ["build_model_client"]
