"""Web API 集成测试。

测试 FastAPI 应用的 HTTP 接口、静态文件服务和上传功能。
"""

from pathlib import Path
import os

import httpx
import pytest

from recording_agent.app import create_app
from recording_agent.config import Config


def make_app(tmp_path: Path):
    """创建测试应用实例。

    Args:
        tmp_path: 临时目录路径。

    Returns:
        FastAPI 应用实例。
    """
    c = Config(
        tmp_path / 'audio',
        tmp_path / 'audio' / 'result',
        'http://asr.test/x',
        stable_seconds=0.01,
        database_url=os.environ['TEST_DATABASE_URL'],
    )
    app = create_app(c, start_background=False)
    with app.state.db.engine.begin() as x:
        x.execute(__import__('sqlalchemy').text('TRUNCATE recordings RESTART IDENTITY CASCADE'))
    app.state.service.enqueue = lambda _: None
    return app


@pytest.mark.asyncio
async def test_home_health_stats_and_static(tmp_path: Path) -> None:
    """测试首页、健康检查、统计和静态文件接口。"""
    transport = httpx.ASGITransport(app=make_app(tmp_path))
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
        assert (await client.get('/')).status_code == 200
        assert '录音工作台' in (await client.get('/')).text
        assert '录音管家' in (await client.get('/')).text
        assert (await client.get('/api/v1/health')).json()['database'] == 'postgresql'
        assert (await client.get('/api/v1/stats')).json()['all'] == 0
        assert (await client.get('/api/v1/recordings')).json() == []
        assert (await client.get('/static/app.css')).status_code == 200
        assert (await client.get('/static/app.js')).status_code == 200
        assert (await client.get('/chat')).status_code == 200
        assert (await client.post('/api/v1/chat', json={'session_id': 'x', 'message': 'hi'})).status_code == 503


@pytest.mark.asyncio
async def test_upload_validation_dedup_and_paths(tmp_path: Path) -> None:
    """测试上传验证、去重和路径处理。"""
    app = make_app(tmp_path)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
        assert (await client.post('/api/v1/upload', files={'file': ('../evil.exe', b'x')})).status_code == 400
        r = await client.post('/api/v1/upload', files={'file': ('../../safe.wav', b'audio')})
        assert r.status_code == 201
        row = r.json()
        assert row['original_filename'] == 'safe.wav'
        assert Path(row['original_path']).parent == app.state.config.audio_dir
        assert (await client.post('/api/v1/upload', files={'file': ('copy.wav', b'audio')})).status_code == 409
        assert (await client.get(f"/api/v1/recordings/{row['id']}/audio")).content == b'audio'
        assert (await client.get('/api/v1/recordings/999')).status_code == 404