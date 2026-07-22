"""文档生成模块。

提供转写文本的标题提取、周目录生成和 Word 文档生成功能。
"""

from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


def clean_title(transcript: str, fallback: str, max_length: int = 28) -> str:
    """从转写文本中提取标题。

    从转写文本的第一个有效句子中提取标题，去除特殊字符。

    Args:
        transcript: 转写文本。
        fallback: 回退文件名。
        max_length: 标题最大长度。

    Returns:
        清理后的标题字符串。
    """
    text = re.sub(r"\s+", " ", transcript).strip()
    pieces = re.split(r"[。！？!?；;\n]+", text)
    candidate = next((p.strip(" ，,：:") for p in pieces if re.search(r"[一-鿿A-Za-z0-9]", p)), "")
    candidate = candidate or Path(fallback).stem
    candidate = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", candidate).strip(" ._")
    return (candidate[:max_length] or "未命名录音")


def iso_week_directory(modified_at: float) -> str:
    """根据修改时间生成 ISO 周目录名。

    格式：YYYY-WWW(MMDD-MMDD)，如 2026-W30(0720-0726)。

    Args:
        modified_at: Unix 时间戳。

    Returns:
        ISO 周目录名字符串。
    """
    dt = datetime.fromtimestamp(modified_at).astimezone()
    monday = dt.date() - __import__("datetime").timedelta(days=dt.weekday())
    sunday = monday + __import__("datetime").timedelta(days=6)
    iso_year, week, _ = dt.isocalendar()
    return f"{iso_year}-W{week:02d}({monday:%m%d}-{sunday:%m%d})"


def _font(run, size: float, bold: bool = False) -> None:
    """设置文本格式。

    Args:
        run: docx 文本运行对象。
        size: 字号。
        bold: 是否加粗。
    """
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    run.font.size = Pt(size)
    run.bold = bold


def generate_word(
    record: dict,
    transcript: str,
    title: str,
    language: str | None,
    task_id: str | None,
    result_dir: Path,
) -> Path:
    """生成 Word 文档。

    根据录音记录和转写内容生成格式化的 Word 文档。

    Args:
        record: 录音记录字典。
        transcript: 转写文本。
        title: 文档标题。
        language: 识别语言。
        task_id: ASR 任务 ID。
        result_dir: 结果输出目录。

    Returns:
        生成的 Word 文件路径。
    """
    out_dir = result_dir / iso_week_directory(record["modified_at"])
    out_dir.mkdir(parents=True, exist_ok=True)
    dt = datetime.fromtimestamp(record["modified_at"]).astimezone()
    safe_title = clean_title(title, record["original_filename"])
    final = out_dir / f"{dt:%Y%m%d-%H%M}_{safe_title}_{record['id']}.docx"
    document = Document()
    section = document.sections[0]
    title_p = document.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(title_p.add_run(title), 18, True)
    meta = [
        f"原始录音：{record['original_filename']}",
        f"转写时间：{datetime.now().astimezone():%Y-%m-%d %H:%M:%S}",
        f"识别语言：{language or '未知'}",
    ]
    if task_id:
        meta.append(f"task_id：{task_id}")
    for line in meta:
        p = document.add_paragraph()
        _font(p.add_run(line), 10)
    document.add_paragraph()
    paragraphs = [p.strip() for p in re.split(r"(?:\r?\n)+|(?<=[。！？!?])\s*", transcript) if p.strip()]
    for chunk in paragraphs:
        p = document.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(24)
        p.paragraph_format.line_spacing = 1.5
        p.paragraph_format.space_after = Pt(8)
        _font(p.add_run(chunk), 12)
    fd, temp_name = tempfile.mkstemp(prefix=".recording-agent-", suffix=".docx", dir=out_dir)
    os.close(fd)
    try:
        document.save(temp_name)
        os.replace(temp_name, final)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return final