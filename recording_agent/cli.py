"""命令行入口模块。

提供 uvicorn 启动 FastAPI 应用的命令行接口。
"""

import argparse
import logging

import uvicorn

from .app import create_app
from .config import load_config


def main() -> None:
    """启动录音沉淀 Agent Web 服务。

    解析命令行参数，加载配置，启动 uvicorn 服务器。
    """
    parser = argparse.ArgumentParser(description="个人录音沉淀 Agent")
    parser.add_argument("--config", default="config.toml")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    config = load_config(args.config)
    uvicorn.run(create_app(config), host=config.host, port=config.port)