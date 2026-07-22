"""录音发现与监控服务模块。

提供录音文件的自动发现、哈希计算、去重和入队功能。
支持文件系统监控和定时扫描两种发现机制。
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .config import Config
from .db import Database

log = logging.getLogger(__name__)
AUDIO_EXTENSIONS = {'.wav', '.m4a', '.mp3', '.flac', '.ogg', '.aac', '.wma'}


def sha256_file(path: str | Path) -> str:
    """计算文件的 SHA256 哈希值。

    使用流式读取，支持大文件计算。

    Args:
        path: 文件路径。

    Returns:
        文件的 SHA256 哈希值（十六进制字符串）。
    """
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

class RecordingService:
    """录音发现服务。

    监控指定目录中的音频文件，发现新文件后计算哈希、去重并加入处理队列。
    使用 watchdog 监控文件系统事件，同时运行定时扫描以处理遗漏的文件。

    Attributes:
        config: 配置对象。
        db: 数据库连接。
        stop_event: 停止信号事件。
        observer: 文件系统监控器。
        thread: 后台扫描线程。
    """

    def __init__(self, config: Config, db: Database, enqueue=None):
        """初始化录音发现服务。

        Args:
            config: 配置对象。
            db: 数据库连接。
            enqueue: 入队回调函数，接收 record_id 参数。默认使用 Celery 异步任务。
        """
        self.config, self.db = config, db
        self.enqueue = enqueue or self._celery_enqueue
        self.stop_event = threading.Event()
        self.observer = None
        self.thread = None

    def _celery_enqueue(self, record_id: int) -> None:
        """使用 Celery 将录音加入处理队列。

        Args:
            record_id: 录音记录 ID。
        """
        from .tasks import transcribe_recording
        transcribe_recording.delay(record_id)

    def eligible(self, path: str | Path) -> bool:
        """检查文件是否符合处理条件。

        检查文件是否存在、扩展名是否为音频格式、是否在结果目录外。

        Args:
            path: 文件路径。

        Returns:
            是否符合处理条件。
        """
        path = Path(path)
        try:
            return path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS and not path.resolve().is_relative_to(self.config.result_dir.resolve())
        except OSError:
            return False

    def stable(self, path: str | Path) -> bool:
        """检查文件是否稳定（不再写入）。

        通过比较修改时间和稳定阈值判断文件是否完成写入。

        Args:
            path: 文件路径。

        Returns:
            文件是否稳定。
        """
        try:
            st = Path(path).stat()
            return st.st_size > 0 and time.time() - st.st_mtime >= self.config.stable_seconds
        except OSError:
            return False

    def discover(self, path: str | Path) -> bool:
        """发现并处理单个录音文件。

        检查文件是否符合条件、是否稳定，计算哈希去重后加入数据库和队列。

        Args:
            path: 文件路径。

        Returns:
            是否为新发现的录音（True）或已存在/不符合条件（False）。
        """
        path = Path(path)
        if not self.eligible(path) or not self.stable(path):
            return False
        try:
            row, created = self.db.add(path, sha256_file(path))
            if created:
                self.enqueue(row['id'])
            return created
        except Exception as e:
            log.warning('发现录音失败 %s: %s', path, e)
            return False

    def scan(self) -> int:
        """扫描音频目录，发现所有新录音。

        Returns:
            新发现的录音数量。
        """
        return sum(self.discover(p) for p in self.config.audio_dir.rglob('*'))

    def _scanner(self) -> None:
        """后台扫描循环。"""
        while not self.stop_event.is_set():
            self.scan()
            self.stop_event.wait(self.config.scan_interval_seconds)

    def start(self, initial_scan: bool = True) -> None:
        """启动录音发现服务。

        启动文件系统监控和定时扫描线程。

        Args:
            initial_scan: 是否在启动时执行初始扫描。
        """
        if initial_scan:
            self.scan()
        service = self

        class Handler(FileSystemEventHandler):
            def on_created(self, event):
                if not event.is_directory:
                    threading.Timer(service.config.stable_seconds, service.discover, args=[Path(event.src_path)]).start()

            def on_moved(self, event):
                if not event.is_directory:
                    threading.Timer(service.config.stable_seconds, service.discover, args=[Path(event.dest_path)]).start()
        self.observer = Observer()
        self.observer.schedule(Handler(), str(self.config.audio_dir), recursive=True)
        self.observer.start()
        self.thread = threading.Thread(target=self._scanner, daemon=True, name='recording-scan')
        self.thread.start()

    def stop(self) -> None:
        """停止录音发现服务。"""
        self.stop_event.set()
        if self.observer:
            self.observer.stop()
            self.observer.join(5)
        if self.thread:
            self.thread.join(5)
