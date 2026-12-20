import os
import asyncio
import time
from pathlib import Path
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="AI 外贸自动化工作台", version="2.0.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# API secrets remain on the server and are never sent to browser JavaScript.
PROVIDERS = {
    "chatgpt": {"name": "ChatGPT", "base": "https://api.openai.com/v1", "key_env": "OPENAI_API_KEY", "model_env": "OPENAI_MODEL", "default_model": "gpt-4.1-mini", "api_type": "openai"},
    "gemini": {"name": "Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai", "key_env": "GEMINI_API_KEY", "model_env": "GEMINI_MODEL", "default_model": "gemini-2.5-flash", "api_type": "openai"},
    "doubao": {"name": "豆包", "base": "https://ark.cn-beijing.volces.com/api/v3", "key_env": "DOUBAO_API_KEY", "model_env": "DOUBAO_MODEL", "default_model": "", "api_type": "openai"},
    "deepseek": {"name": "DeepSeek", "base": "https://api.deepseek.com", "key_env": "DEEPSEEK_API_KEY", "model_env": "DEEPSEEK_MODEL", "default_model": "deepseek-chat", "api_type": "openai"},
    "claude": {"name": "Claude", "base": "https://api.anthropic.com/v1", "key_env": "CLAUDE_API_KEY", "model_env": "CLAUDE_MODEL", "default_model": "", "api_type": "anthropic"},
    "glm": {"name": "智谱 GLM", "base": "https://open.bigmodel.cn/api/paas/v4", "key_env": "GLM_API_KEY", "model_env": "GLM_MODEL", "default_model": "glm-4-flash", "api_type": "openai"},
    "kimi": {"name": "Kimi", "base": "https://api.moonshot.cn/v1", "key_env": "KIMI_API_KEY", "model_env": "KIMI_MODEL", "default_model": "moonshot-v1-8k", "api_type": "openai"},
    "qwen": {"name": "通义千问", "base": "https://dashscope.aliyuncs.com/compatible-mode/v1", "key_env": "QWEN_API_KEY", "model_env": "QWEN_MODEL", "default_model": "qwen-plus", "api_type": "openai"},
}

class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    system_prompt: str = Field(default="你是一名专业、准确、实用的 AI 助手。请根据用户使用的语言回答。", max_length=4000)
    providers: list[str] = Field(default_factory=lambda: list(PROVIDERS.keys()), max_length=8)

def require_auth(authorization: Optional[str]):
    password = os.getenv("APP_PASSWORD", "")
    if not password:
        raise HTTPException(status_code=503, detail="网站尚未设置 APP_PASSWORD，请联系管理员。")
    if authorization != f"Bearer {password}":
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。")

@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/api/health")
async def health():
    return {"ok": True, "app": "AI 外贸自动化工作台", "version": "2.0.0"}

@app.post("/api/login")
async def login(req: LoginRequest):
    password = os.getenv("APP_PASSWORD", "")
    if not password:
        raise HTTPException(status_code=503, detail="服务器未设置 APP_PASSWORD。")
    if req.password != password:
        raise HTTPException(status_code=401, detail="密码不正确。")
    return {"token": password}

@app.get("/api/providers")
async def providers(authorization: Optional[str] = Header(default=None)):
    require_auth(authorization)
    result = []
    for pid, p in PROVIDERS.items():
        key = os.getenv(p["key_env"], "")
        model = os.getenv(p["model_env"], p["default_model"])
        result.append({"id": pid, "name": p["name"], "configured": bool(key and model), "model": model if key and model else ""})
    return {"providers": result}

async def ask_one(client: httpx.AsyncClient, pid: str, message: str, system_prompt: str):
    p = PROVIDERS[pid]
    key = os.getenv(p["key_env"], "")
    model = os.getenv(p["model_env"], p["default_model"])
    if not key:
        return {"id": pid, "name": p["name"], "status": "not_configured", "error": f"尚未在服务器配置 {p['key_env']}。"}
    if not model:
        return {"id": pid, "name": p["name"], "status": "not_configured", "error": f"尚未配置模型 ID：请设置 {p['model_env']}。"}
    started = time.perf_counter()
    try:
        if p["api_type"] == "anthropic":
            response = await client.post(
                p["base"].rstrip("/") + "/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": model, "max_tokens": 4096, "system": system_prompt,
                      "messages": [{"role": "user", "content": message}]},
            )
        else:
            response = await client.post(
                p["base"].rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model, "messages": [{"role": "system", "content": system_prompt},
                      {"role": "user", "content": message}], "stream": False},
            )
        elapsed = round(time.perf_counter() - started, 2)
        if response.is_error:
            try:
                payload = response.json()
                detail = payload.get("error", {}).get("message") or payload.get("message") or response.text[:500]
            except Exception:
                detail = response.text[:500]
            return {"id": pid, "name": p["name"], "status": "error", "error": f"接口返回 HTTP {response.status_code}: {detail}", "seconds": elapsed}
        data = response.json()
        if p["api_type"] == "anthropic":
            answer = "\\n".join(block.get("text", "") for block in data.get("content", []) if isinstance(block, dict) and block.get("type") == "text")
        else:
            answer = data["choices"][0]["message"]["content"]
            if isinstance(answer, list):
                answer = "\\n".join(x.get("text", "") for x in answer if isinstance(x, dict))
        return {"id": pid, "name": p["name"], "status": "success", "answer": str(answer), "seconds": elapsed, "model": model}
    except httpx.TimeoutException:
        return {"id": pid, "name": p["name"], "status": "error", "error": "请求超时（120 秒）。"}
    except Exception as exc:
        return {"id": pid, "name": p["name"], "status": "error", "error": str(exc)[:500]}

@app.post("/api/chat")
async def chat(req: ChatRequest, authorization: Optional[str] = Header(default=None)):
    require_auth(authorization)
    selected = list(dict.fromkeys(req.providers))
    if not selected:
        raise HTTPException(status_code=400, detail="请至少选择一个 AI。")
    if any(pid not in PROVIDERS for pid in selected):
        raise HTTPException(status_code=400, detail="包含不支持的模型。")
    timeout = httpx.Timeout(120.0, connect=20.0)
    async with httpx.AsyncClient(timeout=timeout, limits=httpx.Limits(max_connections=10, max_keepalive_connections=5)) as client:
        results = await asyncio.gather(*(ask_one(client, pid, req.message, req.system_prompt) for pid in selected))
    return {"results": results}

# Register the collaboration API after ask_one is defined.
from .agent_hub import router as agent_hub_router
app.include_router(agent_hub_router)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
