# AI 集合体网页版 1.0

六个模型并行回答：ChatGPT、DeepSeek、豆包、Kimi、通义千问、智谱 GLM。

## 架构与安全

- FastAPI 后端同时请求已选模型。
- HTML/CSS/JavaScript 前端由同一服务提供，无需单独部署前端。
- API Key 只放在服务器环境变量中，不发送到浏览器。
- 单管理员密码登录；建议部署在 HTTPS 域名下。
- 当前版本不提供多用户账号、配额、计费或速率限制，不适合直接开放给公众。

## 本地运行（Windows / macOS / Linux）

需要 Python 3.11 或更新版本（推荐 3.13）。

1. 解压项目。
2. 在项目根目录打开终端。
3. 创建虚拟环境：
   - Windows: `py -3.13 -m venv .venv`
   - macOS/Linux: `python3 -m venv .venv`
4. 激活：
   - Windows CMD: `.venv\\Scripts\\activate`
   - PowerShell: `.venv\\Scripts\\Activate.ps1`
   - macOS/Linux: `source .venv/bin/activate`
5. 安装依赖：`pip install -r requirements.txt`
6. 设置环境变量。最简单方式是在终端中逐项设置，或用部署平台的 Environment Variables 页面填写。
7. 启动：`uvicorn app.main:app --host 127.0.0.1 --port 8000`
8. 浏览器打开 `http://127.0.0.1:8000`。

Windows CMD 设置示例（仅当前终端窗口有效）：
`set APP_PASSWORD=替换成强密码`
`set OPENAI_API_KEY=你的OpenAIKey`
`set OPENAI_MODEL=gpt-4.1-mini`

其他五家依照 `.env.example` 的变量名设置。不要把真实密钥提交到代码仓库。

## Render 在线部署

1. 注册 Render 账号并登录。
2. 将解压后的项目上传到你自己的 GitHub 私有仓库（不要上传 `.env` 或任何真实 API Key）。
3. Render 控制台选择 New -> Blueprint，连接该 GitHub 仓库。
4. Render 读取 `render.yaml` 创建服务。
5. 在服务的 Environment 页面填写 `APP_PASSWORD` 和你已开通的 API Key。
6. 确认各模型 ID。豆包的 `DOUBAO_MODEL` 必须填写火山方舟控制台中对应的推理接入点 ID；其他模型 ID 也应按各自账号可用模型核对。
7. 部署完成后，打开 Render 提供的 `https://...onrender.com` 地址。
8. 输入 APP_PASSWORD 登录。

注意：
- Render 的免费实例可能休眠、冷启动或有使用限制；生产使用请查看当前套餐和持久化/运行限制。
- 这是单管理员 MVP。不要将链接和密码公开分享；如果要给团队多人使用，需要增加用户系统、权限、限流、用量统计和账单隔离。
- 同时请求六家模型会产生六笔 API 费用；超时、区域、余额、模型权限均可能导致个别模型失败。
- 通义千问接口按账号地域选择：中国内地和国际站的 Base URL 可能不同。请以控制台文档为准。
- OpenAI-compatible 接口并不保证所有模型完全兼容；如服务商接口格式变化，需要调整 `ask_one()`。
- 当前聊天不持久化在服务器数据库中；如需跨设备历史记录，下一版增加用户隔离的数据库。

## 环境变量

见 `.env.example`。所有密钥仅配置在服务器环境变量中。

## API

- `GET /api/health`
- `POST /api/login`
- `GET /api/providers`（需 Bearer token）
- `POST /api/chat`（需 Bearer token）
