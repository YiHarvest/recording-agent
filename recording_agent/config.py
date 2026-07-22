"""配置模块。

提供 TOML 配置文件加载和环境变量覆盖功能。
"""

from __future__ import annotations

import tomllib
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    """录音代理配置数据类。

    Attributes:
        audio_dir: 音频文件监视目录。
        result_dir: 转写结果输出目录。
        asr_url: ASR 服务 URL。
        language: 转写语言，默认自动检测。
        request_timeout_seconds: ASR 请求超时秒数。
        max_retries: ASR 最大重试次数。
        host: Web 服务监听地址。
        port: Web 服务监听端口。
        scan_interval_seconds: 扫描间隔秒数。
        stable_seconds: 文件稳定判定秒数。
        max_upload_mb: 上传文件最大 MB 数。
        database_url: PostgreSQL 数据库连接串。
        redis_url: Redis 连接串。
        llm_enabled: 是否启用 LLM 分析。
        llm_base_url: LLM API 基础 URL。
        llm_api_key: LLM API 密钥。
        llm_model: LLM 模型名称。
        llm_timeout_seconds: LLM 请求超时秒数。
        llm_max_output_tokens: LLM 最大输出 token 数。
        llm_temperature: LLM 温度参数。
        llm_supports_tools: LLM 是否支持工具调用。
        llm_max_transcript_chars: LLM 分析时最大字符数。
    """
    audio_dir: Path
    result_dir: Path
    asr_url: str
    language: str = "auto"
    request_timeout_seconds: float = 1800
    max_retries: int = 3
    host: str = "127.0.0.1"
    port: int = 8765
    scan_interval_seconds: float = 30
    stable_seconds: float = 5
    max_upload_mb: int = 2048
    database_url: str = "postgresql+psycopg://recording_agent:recording_agent@127.0.0.1:5432/recording_agent"
    redis_url: str = "redis://127.0.0.1:6379/0"
    llm_enabled: bool = False
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 120
    llm_max_output_tokens: int = 4096
    llm_temperature: float = 0.2
    llm_supports_tools: bool = True
    llm_max_transcript_chars: int = 60000

    def validate(self) -> None:
        """验证配置参数有效性。

        Raises:
            ValueError: 当配置参数无效时抛出。
        """
        if not self.asr_url.startswith(("http://", "https://")):
            raise ValueError("asr_url 必须是 HTTP(S) 地址")
        if not (1 <= self.port <= 65535):
            raise ValueError("port 必须在 1..65535")
        for key in ("request_timeout_seconds", "scan_interval_seconds", "stable_seconds", "max_upload_mb"):
            if getattr(self, key) <= 0:
                raise ValueError(f"{key} 必须大于 0")
        if self.max_retries < 1:
            raise ValueError("max_retries 必须至少为 1")
        if not self.database_url.startswith("postgresql"):
            raise ValueError("DATABASE_URL 必须使用 PostgreSQL")
        if self.llm_enabled and not all((self.llm_base_url, self.llm_api_key, self.llm_model)):
            raise ValueError("LLM_ENABLED=true 时必须配置 LLM_BASE_URL、LLM_API_KEY 和 LLM_MODEL")

    def prepare(self) -> None:
        self.validate()
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.result_dir.mkdir(parents=True, exist_ok=True)


def load_config(path: str | Path) -> Config:
    config_path = Path(path).expanduser().resolve()
    load_dotenv(config_path.parent / ".env", override=False)
    with config_path.open("rb") as handle:
        raw = tomllib.load(handle)
    raw["audio_dir"] = Path(raw["audio_dir"]).expanduser().resolve()
    raw["result_dir"] = Path(raw["result_dir"]).expanduser().resolve()
    env = os.environ
    def boolean(name: str, default: bool) -> bool:
        return env.get(name, str(default)).lower() in {"1", "true", "yes", "on"}
    overrides = {
        "database_url": env.get("DATABASE_URL"), "redis_url": env.get("REDIS_URL"),
        "llm_enabled": boolean("LLM_ENABLED", False), "llm_base_url": env.get("LLM_BASE_URL"),
        "llm_api_key": env.get("LLM_API_KEY"), "llm_model": env.get("LLM_MODEL"),
        "llm_timeout_seconds": float(env.get("LLM_TIMEOUT_SECONDS", "120")),
        "llm_max_output_tokens": int(env.get("LLM_MAX_OUTPUT_TOKENS", "4096")),
        "llm_temperature": float(env.get("LLM_TEMPERATURE", "0.2")),
        "llm_supports_tools": boolean("LLM_SUPPORTS_TOOLS", True),
        "llm_max_transcript_chars": int(env.get("LLM_MAX_TRANSCRIPT_CHARS", "60000")),
        "host": env.get("HOST"), "port": int(env["PORT"]) if env.get("PORT") else None,
    }
    raw.update({k: v for k, v in overrides.items() if v is not None})
    config = Config(**raw)
    config.prepare()
    return config
