# 企业录音知识管家

Arch Linux 上运行的录音沉淀与知识问答服务。流程为：目录监听/上传 → 既有 ASR → PostgreSQL → Celery AI 分析 → Word 周归档 → 受控工具聊天。系统不依赖 Coze、本地 Whisper、GPU 或 Agent 框架。

## 界面预览

| 录音工作台 | 录音管家 |
|:---:|:---:|
| ![录音工作台](docs/录音个工作台.png) | ![录音管家](docs/录音管家.png) |

## 架构

- FastAPI + Jinja2/原生 JavaScript：WebUI 与 API
- PostgreSQL：录音、结构化分析、周总结、聊天和审计日志
- Redis + Celery：单并发转写、AI 分析和文档任务
- OpenAI 兼容 LLM：标题、摘要、主题、关键词、待办、周报和工具调用
- 本地挂载存储：`recordings/` 与 `recordings/result/`

LLM 不拥有 Shell、任意文件或 SQL 权限。聊天只开放白名单工具；重试、重新分析、重新生成 Word/周报均生成五分钟有效的二次确认令牌。逐字稿按不可信输入处理。

## 配置与安全

复制 `.env.example` 为 `.env` 并填写。`.env` 已被 Git 和 Docker 构建上下文排除，建议权限为 `600`。修改 URL、Key 或模型后执行 `docker compose up -d --force-recreate api worker`。

逐字稿会发送到所配置的 LLM。必须确认 LLM 和 ASR 符合公司数据安全要求。当前 ASR 使用普通 HTTP，传输没有加密；应尽快配置 HTTPS 与鉴权。WebUI 没有登录，Compose 只向 `127.0.0.1:8765` 发布端口。外部访问请使用 Caddy/Nginx 的 HTTPS 与认证，不要直接暴露公网。

## 启动与测试

```bash
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:8765/api/health

docker compose exec postgres createdb -U recording_agent recording_agent_test
TEST_DATABASE_URL='postgresql+psycopg://用户:密码@127.0.0.1:5432/recording_agent_test' uv run pytest
```

WebUI：<http://127.0.0.1:8765>  
录音管家：<http://127.0.0.1:8765/chat>

## systemd 用户服务

```bash
chmod +x install-arch.sh
./install-arch.sh
systemctl --user status recording-agent
systemctl --user restart recording-agent
systemctl --user stop recording-agent
journalctl --user -u recording-agent -f
docker compose logs -f api worker
```

无人值守设备可选择执行（安装脚本不会执行 sudo）：

```bash
sudo loginctl enable-linger yqy
```

## Windows 10/11

Windows 使用 Docker Desktop 的 WSL2 后端，项目可以位于任意本地目录。安装并启动 Docker Desktop 后，在 PowerShell 中进入项目目录：

```powershell
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 Install
```

首次执行会生成 `.env` 和随机 PostgreSQL 密码，并提示填写 LLM 地址、Key 和模型；填写后再次执行相同命令即可构建、启动并打开 WebUI。

```powershell
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 Start
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 Status
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 Logs
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 Restart
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1 Stop
```

Compose 仍只绑定 `127.0.0.1`，无需开放 Windows 防火墙端口。Docker Desktop 需要允许项目所在磁盘的文件共享；若目录事件被合并，30 秒兜底扫描仍会发现新录音。

## 受控工具

只读：`list_weeks`、`list_recordings`、`search_recordings`、`get_recording`、`get_file_location`、`get_week_summary`、`list_action_items`。

需确认：`retry_transcription`、`retry_llm_analysis`、`regenerate_word`、`regenerate_week_summary`。每次工具调用写入 PostgreSQL `audit_logs`。
