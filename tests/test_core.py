"""核心功能单元测试。

测试 ASR 客户端、数据库操作、文档生成和服务发现功能。
"""

import json
import os
import time
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from docx import Document

from recording_agent.asr import ASRClient, ASRError
from recording_agent.config import Config
from recording_agent.db import Database
from recording_agent.documents import clean_title, generate_word, iso_week_directory
from recording_agent.service import RecordingService, sha256_file


def cfg(tmp_path: Path) -> Config:
    """创建测试配置。

    Args:
        tmp_path: 临时目录路径。

    Returns:
        测试配置对象。
    """
    c = Config(
        tmp_path / 'audio',
        tmp_path / 'audio' / 'result',
        'http://asr.test/api/v1/asr',
        stable_seconds=0.01,
        scan_interval_seconds=0.1,
        database_url=os.environ['TEST_DATABASE_URL'],
    )
    c.prepare()
    return c


@pytest.mark.asyncio
async def test_asr_contract_and_parse(tmp_path: Path) -> None:
    """测试 ASR 客户端请求契约和响应解析。"""
    audio = tmp_path / 'a.m4a'
    audio.write_bytes(b'audio')

    async def handler(request):
        assert request.url.path == '/api/v1/asr'
        assert request.url.params['language'] == 'auto'
        body = await request.aread()
        assert b'name="file"' in body and b'audio' in body
        return httpx.Response(200, json={'text': ' 正常文本 ', 'language': 'zh', 'task_id': 't1'})

    data = await ASRClient('http://asr.test/api/v1/asr', transport=httpx.MockTransport(handler)).transcribe(audio)
    assert data == {'text': '正常文本', 'language': 'zh', 'task_id': 't1'}


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['empty', 'nonjson', 'four', 'five', 'timeout'])
async def test_asr_errors(tmp_path: Path, kind: str) -> None:
    """测试 ASR 客户端错误处理。

    Args:
        tmp_path: 临时目录路径。
        kind: 错误类型（empty/nonjson/four/five/timeout）。
    """
    audio = tmp_path / 'a.wav'
    audio.write_bytes(b'x')
    calls = 0

    async def handler(request):
        nonlocal calls
        calls += 1
        if kind == 'empty':
            return httpx.Response(200, json={'text': ' '})
        if kind == 'nonjson':
            return httpx.Response(200, text='nope')
        if kind == 'four':
            return httpx.Response(400, text='bad')
        if kind == 'five':
            return httpx.Response(503, text='down')
        raise httpx.ReadTimeout('late', request=request)

    with pytest.raises(ASRError):
        await ASRClient('http://asr.test/x', max_retries=3, transport=httpx.MockTransport(handler)).transcribe(audio)
    assert calls == (3 if kind in {'five', 'timeout'} else 1)


def test_hash_dedup_and_recovery(tmp_path: Path) -> None:
    """测试文件哈希去重和服务恢复。"""
    c = cfg(tmp_path)
    db = Database(c.database_url)
    db.initialize()
    with db.engine.begin() as x:
        x.execute(__import__('sqlalchemy').text('TRUNCATE recordings RESTART IDENTITY CASCADE'))
    a = c.audio_dir / 'a.wav'
    b = c.audio_dir / 'b.wav'
    a.write_bytes(b'same')
    b.write_bytes(b'same')
    assert db.add(a, sha256_file(a))[1] is True
    assert db.add(b, sha256_file(b))[1] is False
    row = db.list()[0]
    assert db.claim(row['id'])['status'] == 'processing'
    db.initialize()
    assert db.list()[0]['status'] == 'pending'


def test_title_week_and_word(tmp_path: Path) -> None:
    """测试标题提取、周目录生成和 Word 文档生成。"""
    assert clean_title('  。 项目  讨论今天开始！ 后文', 'x.wav') == '项目 讨论今天开始'
    ts = datetime(2026, 7, 22, 10, 30).astimezone().timestamp()
    assert iso_week_directory(ts) == '2026-W30(0720-0726)'
    record = {'id': 12, 'modified_at': ts, 'original_filename': '录音.wav'}
    path = generate_word(record, '第一段。\n第二段。', '项目讨论', 'zh', 'task', tmp_path)
    doc = Document(path)
    assert '项目讨论' in '\n'.join(p.text for p in doc.paragraphs)


@pytest.mark.asyncio
async def test_complete_pipeline(tmp_path: Path) -> None:
    """测试完整的录音发现和处理流程。"""
    c = cfg(tmp_path)
    db = Database(c.database_url)
    db.initialize()
    with db.engine.begin() as x:
        x.execute(__import__('sqlalchemy').text('TRUNCATE recordings RESTART IDENTITY CASCADE'))
    audio = c.audio_dir / 'flow.wav'
    audio.write_bytes(b'data')
    queued = []
    service = RecordingService(c, db, queued.append)
    time.sleep(0.02)
    assert service.scan() == 1
    row = db.list()[0]
    assert queued == [row['id']] and row['status'] == 'pending'