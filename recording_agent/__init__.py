"""个人录音沉淀 Agent 核心模块。

该模块提供录音文件的自动发现、转写、分析和检索功能。
主要组件:
    - service: 录音文件发现与监控服务
    - asr: 语音识别客户端
    - llm: LLM 分析客户端
    - db: 数据库操作
    - assistant: 录音管家对话助手
    - app: FastAPI Web 应用
    - tasks: Celery 异步任务
"""

__version__ = "0.1.0"

