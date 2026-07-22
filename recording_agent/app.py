"""FastAPI Web 应用模块。

提供录音管理的 Web 界面和 REST API。
包含录音列表、上传、状态查询、重试和下载等功能。
"""

from __future__ import annotations

import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import Config, load_config
from .db import Database
from .service import AUDIO_EXTENSIONS, RecordingService, sha256_file


def create_app(config: Config | None = None, *, start_background: bool = True) -> FastAPI:
    """创建 FastAPI 应用实例。

    初始化数据库、服务和路由。

    Args:
        config: 配置对象，默认从环境变量加载。
        start_background: 是否启动后台扫描服务。

    Returns:
        FastAPI 应用实例。
    """
    config = config or load_config(os.environ.get("RECORDING_AGENT_CONFIG", "config.toml"))
    config.prepare()
    db = Database(config.database_url)
    db.initialize()
    service = RecordingService(config, db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """应用生命周期管理。"""
        if start_background:
            service.start()
        yield
        if start_background:
            service.stop()

    app = FastAPI(title="个人录音沉淀 Agent", version="0.1.0", lifespan=lifespan)
    base = Path(__file__).parent
    app.mount("/static", StaticFiles(directory=base / "static"), name="static")
    templates = Jinja2Templates(directory=base / "templates")
    app.state.config, app.state.db, app.state.service = config, db, service

    @app.get("/")
    def index(request: Request):
        """渲染首页。

        Args:
            request: 请求对象。

        Returns:
            首页模板响应。
        """
        return templates.TemplateResponse(
            request,
            "index.html",
            {"insecure_asr": config.asr_url.startswith("http://"), "llm_enabled": config.llm_enabled},
        )

    @app.get("/api/v1/health")
    def health():
        """健康检查接口。

        Returns:
            服务状态信息。
        """
        db.one("SELECT 1 ok")
        return {"status": "ok", "database": "postgresql", "llm_enabled": config.llm_enabled}

    @app.get("/api/v1/stats")
    def stats():
        """获取录音统计信息。

        Returns:
            各状态录音数量统计。
        """
        return db.stats()

    @app.get("/api/v1/recordings")
    def recordings(search: str = ""):
        """获取录音列表。

        Args:
            search: 搜索关键词。

        Returns:
            录音记录列表。
        """
        return db.list(search)

    def require_record(record_id: int):
        """获取录音记录，不存在则抛出 404。

        Args:
            record_id: 录音记录 ID。

        Returns:
            录音记录字典。

        Raises:
            HTTPException: 记录不存在时抛出 404。
        """
        record = db.get(record_id)
        if not record:
            raise HTTPException(404, "任务不存在")
        return record

    @app.get("/api/v1/recordings/{record_id}")
    def recording(record_id: int):
        """获取单个录音详情。

        Args:
            record_id: 录音记录 ID。

        Returns:
            录音记录字典。
        """
        return require_record(record_id)

    @app.post("/api/v1/upload", status_code=201)
    async def upload(file: UploadFile = File(...)):
        """上传音频文件。

        Args:
            file: 上传的文件对象。

        Returns:
            新创建的录音记录。

        Raises:
            HTTPException: 文件格式不支持、文件过大或重复时抛出相应错误。
        """
        filename = Path(file.filename or "").name
        suffix = Path(filename).suffix.lower()
        if not filename or suffix not in AUDIO_EXTENSIONS:
            raise HTTPException(400, "不支持的音频扩展名")
        max_bytes = config.max_upload_mb * 1024 * 1024
        target = config.audio_dir / filename
        if target.exists():
            target = config.audio_dir / f"{Path(filename).stem}_{__import__('time').time_ns()}{suffix}"
        fd, temp_name = tempfile.mkstemp(prefix=".upload-", suffix=suffix, dir=config.audio_dir)
        os.close(fd)
        size = 0
        try:
            with open(temp_name, "wb") as out:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise HTTPException(413, f"上传文件超过 {config.max_upload_mb} MB")
                    out.write(chunk)
            if size == 0:
                raise HTTPException(400, "音频文件为空")
            os.replace(temp_name, target)
            record, created = db.add(target, sha256_file(target))
            if not created:
                target.unlink(missing_ok=True)
                raise HTTPException(409, detail={"message": "相同内容的录音已存在", "recording_id": record["id"]})
            service.enqueue(record["id"])
            return record
        finally:
            Path(temp_name).unlink(missing_ok=True)

    @app.post("/api/v1/scan")
    def scan():
        """手动触发目录扫描。

        Returns:
            新发现的录音数量。
        """
        return {"discovered": service.scan()}

    @app.post("/api/v1/recordings/{record_id}/retry")
    def retry(record_id: int):
        """重试失败的转写任务。

        Args:
            record_id: 录音记录 ID。

        Returns:
            更新后的状态信息。

        Raises:
            HTTPException: 任务不存在或不可重试时抛出错误。
        """
        require_record(record_id)
        if not db.retry(record_id):
            raise HTTPException(409, "只有失败任务可以重试")
        service.enqueue(record_id)
        return {"status": "pending"}

    @app.post('/api/v1/recordings/{record_id}/retry-analysis')
    def retry_analysis(record_id: int):
        """重试 LLM 分析任务。

        Args:
            record_id: 录音记录 ID。

        Returns:
            更新后的分析状态。

        Raises:
            HTTPException: 转写未完成时抛出错误。
        """
        r = require_record(record_id)
        if r['status'] != 'completed':
            raise HTTPException(409, '转写尚未完成')
        from .tasks import analyze_recording
        analyze_recording.delay(record_id)
        return {'analysis_status': 'queued'}

    @app.get('/chat')
    def chat_page(request: Request):
        """渲染聊天页面。

        Args:
            request: 请求对象。

        Returns:
            聊天页面模板响应。
        """
        return templates.TemplateResponse(
            request,
            'index.html',
            {'insecure_asr': config.asr_url.startswith('http://'), 'llm_enabled': config.llm_enabled}
        )

    @app.post('/api/v1/chat')
    def chat_api(payload: dict):
        """聊天 API 接口。

        Args:
            payload: 包含 message 和 session_id 的请求体。

        Returns:
            聊天响应、来源和确认请求。

        Raises:
            HTTPException: LLM 未启用或参数缺失时抛出错误。
        """
        if not config.llm_enabled:
            raise HTTPException(503, 'LLM 未启用')
        message = str(payload.get('message', '')).strip()
        session = str(payload.get('session_id', '')).strip()
        if not message or not session:
            raise HTTPException(400, 'message 和 session_id 必填')
        from .assistant import ToolRegistry, chat
        try:
            return chat(config, db, ToolRegistry(db, config.redis_url, config), session, message)
        except Exception as e:
            raise HTTPException(502, f'录音管家调用失败：{e}')

    @app.post('/api/v1/chat/confirm')
    def confirm_api(payload: dict):
        """确认执行敏感操作。

        Args:
            payload: 包含 token 和 session_id 的请求体。

        Returns:
            操作执行结果。

        Raises:
            HTTPException: 确认令牌无效或过期时抛出错误。
        """
        from .assistant import ToolRegistry
        try:
            return ToolRegistry(db, config.redis_url, config).confirm(
                str(payload.get('token', '')),
                str(payload.get('session_id', ''))
            )
        except ValueError as e:
            raise HTTPException(409, str(e))

    def known_file(record_id: int, field: str, media_type: str | None = None):
        """获取录音关联文件。

        Args:
            record_id: 录音记录 ID。
            field: 字段名（original_path 或 word_path）。
            media_type: MIME 类型。

        Returns:
            文件响应对象。

        Raises:
            HTTPException: 文件不存在时抛出 404。
        """
        record = require_record(record_id)
        value = record.get(field)
        if not value or not Path(value).is_file():
            raise HTTPException(404, "文件不存在")
        return FileResponse(value, media_type=media_type, filename=Path(value).name)

    @app.get("/api/v1/recordings/{record_id}/audio")
    def audio(record_id: int):
        """下载原始音频文件。

        Args:
            record_id: 录音记录 ID。

        Returns:
            音频文件响应。
        """
        return known_file(record_id, "original_path")

    @app.get("/api/v1/recordings/{record_id}/word")
    def word(record_id: int):
        """下载 Word 文档。

        Args:
            record_id: 录音记录 ID。

        Returns:
            Word 文档文件响应。
        """
        return known_file(record_id, "word_path", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    return app