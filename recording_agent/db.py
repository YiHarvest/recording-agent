"""数据库操作模块。

提供录音记录、周总结、审计日志和聊天消息的 CRUD 操作。
使用 SQLAlchemy 连接 PostgreSQL 数据库。
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


def utcnow() -> datetime:
    """获取当前 UTC 时间。

    Returns:
        带有时区信息的当前 UTC 时间。
    """
    return datetime.now(timezone.utc)


class Database:
    """数据库操作类。

    封装录音记录和相关数据的 CRUD 操作。

    Attributes:
        url: 数据库连接 URL。
        engine: SQLAlchemy 引擎实例。
    """

    def __init__(self, url: str):
        """初始化数据库连接。

        Args:
            url: PostgreSQL 数据库连接 URL。
        """
        self.url = url
        self.engine = create_engine(url, pool_pre_ping=True)

    def initialize(self) -> None:
        """初始化数据库表结构。

        创建 recordings、week_summaries、audit_logs、chat_messages 表。
        同时恢复中断的 processing 状态记录为 pending。
        """
        ddl = """
        CREATE TABLE IF NOT EXISTS recordings (
          id BIGSERIAL PRIMARY KEY, original_path TEXT NOT NULL, original_filename TEXT NOT NULL,
          file_size BIGINT NOT NULL, modified_at DOUBLE PRECISION NOT NULL, sha256 CHAR(64) NOT NULL UNIQUE,
          status VARCHAR(20) NOT NULL CHECK(status IN ('pending','processing','completed','failed')),
          attempts INTEGER NOT NULL DEFAULT 0, title TEXT, transcript TEXT, language TEXT, asr_task_id TEXT,
          word_path TEXT, error TEXT, analysis_status VARCHAR(20) NOT NULL DEFAULT 'not_started',
          analysis_error TEXT, summary TEXT, topics JSONB NOT NULL DEFAULT '[]', keywords JSONB NOT NULL DEFAULT '[]',
          action_items JSONB NOT NULL DEFAULT '[]', created_at TIMESTAMPTZ NOT NULL, started_at TIMESTAMPTZ,
          completed_at TIMESTAMPTZ, updated_at TIMESTAMPTZ NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_recordings_status ON recordings(status);
        CREATE INDEX IF NOT EXISTS idx_recordings_created ON recordings(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_recordings_search ON recordings USING GIN
          (to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(transcript,'') || ' ' || coalesce(summary,'')));
        CREATE TABLE IF NOT EXISTS week_summaries (
          iso_week VARCHAR(8) PRIMARY KEY, content TEXT NOT NULL, source_updated_at TIMESTAMPTZ NOT NULL,
          created_at TIMESTAMPTZ NOT NULL, updated_at TIMESTAMPTZ NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_logs (
          id BIGSERIAL PRIMARY KEY, actor TEXT NOT NULL, tool_name TEXT NOT NULL, arguments JSONB NOT NULL,
          result_summary TEXT, success BOOLEAN NOT NULL, created_at TIMESTAMPTZ NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chat_messages (
          id BIGSERIAL PRIMARY KEY, session_id TEXT NOT NULL, role VARCHAR(20) NOT NULL, content TEXT NOT NULL,
          sources JSONB NOT NULL DEFAULT '[]', created_at TIMESTAMPTZ NOT NULL
        );
        """
        with self.engine.begin() as conn:
            for statement in ddl.split(";"):
                if statement.strip():
                    conn.execute(text(statement))
            conn.execute(
                text("UPDATE recordings SET status='pending', error='服务重启后恢复等待', updated_at=:now WHERE status='processing'"),
                {"now": utcnow()}
            )

    @staticmethod
    def _dict(row) -> dict | None:
        """将 SQL 结果行转换为字典。

        Args:
            row: SQLAlchemy 结果行。

        Returns:
            字典形式的结果，或 None。
        """
        return dict(row._mapping) if row else None

    def one(self, sql: str, params: dict | None = None) -> dict | None:
        """执行查询并返回单行结果。

        Args:
            sql: SQL 查询语句。
            params: 查询参数。

        Returns:
            字典形式的单行结果，或 None。
        """
        with self.engine.connect() as c:
            return self._dict(c.execute(text(sql), params or {}).first())

    def all(self, sql: str, params: dict | None = None) -> list[dict]:
        """执行查询并返回所有结果。

        Args:
            sql: SQL 查询语句。
            params: 查询参数。

        Returns:
            字典列表形式的结果。
        """
        with self.engine.connect() as c:
            return [dict(x._mapping) for x in c.execute(text(sql), params or {})]

    def add(self, path: Path, sha256: str) -> tuple[dict, bool]:
        """添加新录音记录。

        如果已存在相同哈希的记录，则返回已存在的记录。

        Args:
            path: 音频文件路径。
            sha256: 文件 SHA256 哈希值。

        Returns:
            元组（记录字典，是否为新创建）。
        """
        st = path.stat()
        now = utcnow()
        try:
            with self.engine.begin() as c:
                row = c.execute(
                    text("""INSERT INTO recordings(original_path,original_filename,file_size,modified_at,sha256,status,created_at,updated_at)
                      VALUES(:path,:name,:size,:mtime,:sha,'pending',:now,:now) RETURNING *"""),
                    {"path": str(path.resolve()), "name": path.name, "size": st.st_size, "mtime": st.st_mtime, "sha": sha256, "now": now}
                ).first()
            return self._dict(row), True
        except IntegrityError:
            return self.one("SELECT * FROM recordings WHERE sha256=:sha", {"sha": sha256}), False

    def get(self, record_id: int) -> dict | None:
        """获取单个录音记录。

        Args:
            record_id: 录音记录 ID。

        Returns:
            录音记录字典，或 None。
        """
        return self.one("SELECT * FROM recordings WHERE id=:id", {"id": record_id})

    def list(self, search: str = "", limit: int = 500, start: str | None = None, end: str | None = None) -> list[dict]:
        """查询录音记录列表。

        Args:
            search: 搜索关键词。
            limit: 返回数量限制。
            start: 开始日期。
            end: 结束日期。

        Returns:
            录音记录列表。
        """
        where = []
        p = {"limit": limit}
        if search:
            where.append("(title ILIKE :q OR original_filename ILIKE :q OR transcript ILIKE :q OR summary ILIKE :q OR topics::text ILIKE :q OR keywords::text ILIKE :q)")
            p["q"] = f"%{search}%"
        if start:
            where.append("to_timestamp(modified_at)>=:start")
            p["start"] = start
        if end:
            where.append("to_timestamp(modified_at)<:end")
            p["end"] = end
        clause = " WHERE " + " AND ".join(where) if where else ""
        return self.all(f"SELECT * FROM recordings{clause} ORDER BY id DESC LIMIT :limit", p)

    def stats(self) -> dict[str, int]:
        """获取录音状态统计。

        Returns:
            包含各状态数量的字典。
        """
        out = {"all": 0, "pending": 0, "processing": 0, "completed": 0, "failed": 0}
        for r in self.all("SELECT status,count(*) count FROM recordings GROUP BY status"):
            out[r["status"]] = r["count"]
            out["all"] += r["count"]
        return out

    def claim(self, record_id: int) -> dict | None:
        """认领录音记录进行处理。

        将状态从 pending 更改为 processing。

        Args:
            record_id: 录音记录 ID。

        Returns:
            更新后的记录字典，或 None（如果无法认领）。
        """
        with self.engine.begin() as c:
            row = c.execute(
                text("""UPDATE recordings SET status='processing', attempts=attempts+1,started_at=:now,updated_at=:now,error=NULL
                  WHERE id=:id AND status='pending' RETURNING *"""),
                {"id": record_id, "now": utcnow()}
            ).first()
        return self._dict(row)

    def complete(self, id: int, **v) -> None:
        """标记录音处理完成。

        Args:
            id: 录音记录 ID。
            **v: 完成信息（title, transcript, language, task_id, word_path）。
        """
        with self.engine.begin() as c:
            c.execute(
                text("""UPDATE recordings SET status='completed',title=:title,transcript=:transcript,language=:language,
                  asr_task_id=:task_id,word_path=:word_path,error=NULL,completed_at=:now,updated_at=:now WHERE id=:id"""),
                {**v, "id": id, "word_path": str(v["word_path"]), "now": utcnow()}
            )

    def fail(self, id: int, error: str) -> None:
        """标记录音处理失败。

        Args:
            id: 录音记录 ID。
            error: 错误信息。
        """
        with self.engine.begin() as c:
            c.execute(
                text("UPDATE recordings SET status='failed',error=:e,updated_at=:now WHERE id=:id"),
                {"id": id, "e": str(error)[:4000], "now": utcnow()}
            )

    def retry(self, id: int) -> bool:
        """将失败记录重置为待处理状态。

        Args:
            id: 录音记录 ID。

        Returns:
            是否成功重置。
        """
        with self.engine.begin() as c:
            return c.execute(
                text("UPDATE recordings SET status='pending',error=NULL,updated_at=:now WHERE id=:id AND status='failed'"),
                {"id": id, "now": utcnow()}
            ).rowcount == 1

    def set_analysis(self, id: int, status: str, error: str | None = None, data: dict | None = None) -> None:
        """设置 LLM 分析结果。

        Args:
            id: 录音记录 ID。
            status: 分析状态（processing/completed/failed）。
            error: 错误信息（可选）。
            data: 分析结果数据（可选）。
        """
        data = data or {}
        with self.engine.begin() as c:
            c.execute(
                text("""UPDATE recordings SET analysis_status=:s,analysis_error=:e,summary=:summary,
                  topics=CAST(:topics AS JSONB),keywords=CAST(:keywords AS JSONB),action_items=CAST(:actions AS JSONB),title=coalesce(:title,title),updated_at=:now WHERE id=:id"""),
                {
                    "id": id, "s": status, "e": error,
                    "summary": data.get("summary"),
                    "topics": __import__('json').dumps(data.get("topics", [])),
                    "keywords": __import__('json').dumps(data.get("keywords", [])),
                    "actions": __import__('json').dumps(data.get("action_items", [])),
                    "title": data.get("title"),
                    "now": utcnow(),
                }
            )

    def audit(self, tool: str, args: dict, success: bool, result: str = "", actor: str = "web") -> None:
        """记录审计日志。

        Args:
            tool: 工具名称。
            args: 工具参数。
            success: 是否成功。
            result: 结果摘要。
            actor: 操作者。
        """
        with self.engine.begin() as c:
            c.execute(
                text("INSERT INTO audit_logs(actor,tool_name,arguments,result_summary,success,created_at) VALUES(:a,:t,CAST(:args AS JSONB),:r,:s,:n)"),
                {"a": actor, "t": tool, "args": __import__('json').dumps(args), "r": str(result)[:1000], "s": success, "n": utcnow()}
            )
