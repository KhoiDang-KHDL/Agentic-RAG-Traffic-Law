from __future__ import annotations

import json
import logging
from typing import Any

from mcp import Client

from ai.infrastructure.config import settings

logger = logging.getLogger(__name__)

RETRIEVAL_URL = settings.mcp_retrieval_url
RERANK_URL = settings.mcp_rerank_url
TIMEOUT = settings.mcp_timeout_seconds


class MCPToolError(RuntimeError):
    pass


async def call_tool(server: Any, name: str, arguments: dict) -> dict:
    try:
        async with Client(server, read_timeout_seconds=TIMEOUT) as client:
            result = await client.call_tool(name, arguments)
    except Exception as e:
        root = e
        while isinstance(root, BaseExceptionGroup) and root.exceptions:
            root = root.exceptions[0]
        raise MCPToolError(f"Không gọi được '{name}' tại {server}: {type(root).__name__}: {root}") from e

    text = result.content[0].text if result.content else ""
    if result.is_error:
        raise MCPToolError(f"Tool '{name}' báo lỗi: {text[:200]}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise MCPToolError(f"Tool '{name}' trả về không phải JSON: {text[:200]}") from e
