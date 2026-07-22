"""语音识别（ASR）客户端模块。

提供异步 ASR 服务调用接口，支持重试和错误处理。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx


class ASRError(RuntimeError):
    """ASR 调用错误。

    当 ASR 服务返回错误响应或解析失败时抛出。
    """
    pass


class ASRClient:
    """ASR 客户端。

    异步调用 ASR 服务进行语音转写，支持自动重试。

    Attributes:
        url: ASR 服务 URL。
        language: 转写语言，默认自动检测。
        timeout: 请求超时秒数。
        max_retries: 最大重试次数。
        transport: HTTP 传输层（用于测试注入）。
    """

    def __init__(
        self,
        url: str,
        language: str = "auto",
        timeout: float = 1800,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        """初始化 ASR 客户端。

        Args:
            url: ASR 服务 URL。
            language: 转写语言，默认自动检测。
            timeout: 请求超时秒数。
            max_retries: 最大重试次数。
            transport: HTTP 传输层（用于测试注入）。
        """
        self.url, self.language, self.timeout, self.max_retries = url, language, timeout, max_retries
        self.transport = transport

    async def transcribe(self, path: Path) -> dict[str, Any]:
        """异步转写音频文件。

        上传音频文件到 ASR 服务并获取转写结果。

        Args:
            path: 音频文件路径。

        Returns:
            包含以下字段的字典：
                - text: 转写文本。
                - language: 识别的语言。
                - task_id: 任务 ID（可选）。

        Raises:
            ASRError: 当 ASR 调用失败或返回无效结果时抛出。
        """
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                    with path.open("rb") as audio:
                        response = await client.post(self.url, params={"language": self.language}, files={"file": (path.name, audio)})
                if 400 <= response.status_code < 500:
                    raise ASRError(f"ASR 请求被拒绝（HTTP {response.status_code}）：{response.text[:500]}")
                response.raise_for_status()
                try:
                    data = response.json()
                except json.JSONDecodeError as exc:
                    raise ASRError("ASR 返回内容不是有效 JSON") from exc
                text = data.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise ASRError("ASR 返回的 text 为空或格式错误")
                return {"text": text.strip(), "language": data.get("language"), "task_id": data.get("task_id")}
            except ASRError:
                raise
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                last_error = exc
                retryable = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code >= 500
                if not retryable or attempt + 1 >= self.max_retries:
                    break
                await asyncio.sleep(0.1 * (2 ** attempt))
        raise ASRError(f"ASR 调用失败，已尝试 {self.max_retries} 次：{last_error}")

