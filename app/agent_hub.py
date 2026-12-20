import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api", tags=["agent-hub"])

AGENTS = [
    {"id": "chatgpt", "name": "ChatGPT", "role": "总指挥 / 任务调度", "purpose": "拆解任务、分配工作、汇总结果和最终决策"},
    {"id": "gemini", "name": "Gemini", "role": "客户情报", "purpose": "研究目标市场、寻找企业线索并补充来源"},
    {"id": "doubao", "name": "豆包", "role": "客户运营", "purpose": "整理客户资料、更新客户库、执行获准的客户操作"},
    {"id": "deepseek", "name": "DeepSeek", "role": "销售话术", "purpose": "根据客户行业和需求生成个性化开发话术"},
    {"id": "claude", "name": "Claude", "role": "质量审查", "purpose": "检查客户资料、话术、事实依据和风险"},
    {"id": "glm", "name": "智谱 GLM", "role": "错误档案", "purpose": "记录错误、原因、修正方案和复发情况"},
]

def _db_path() -> str:
    return os.getenv("AGENT_DB_PATH", "/tmp/ai_agent_hub.db")

def _connect():
    path = _db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_tasks (
            id TEXT PRIMARY KEY, goal TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, result_json TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT,
            sender TEXT NOT NULL, recipient TEXT NOT NULL, message_type TEXT NOT NULL,
            content TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT,
            agent_id TEXT NOT NULL, error_type TEXT NOT NULL, description TEXT NOT NULL,
            resolution TEXT, created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn

def _now():
    return datetime.now(timezone.utc).isoformat()

def _auth(authorization: Optional[str]):
    password = os.getenv("APP_PASSWORD", "")
    if not password:
        raise HTTPException(status_code=503, detail="服务器尚未配置 APP_PASSWORD。")
    if authorization != f"Bearer {password}":
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。")

def _message(conn, task_id, sender, recipient, message_type, content, status="delivered"):
    conn.execute(
        "INSERT INTO agent_messages(task_id,sender,recipient,message_type,content,status,created_at) VALUES(?,?,?,?,?,?,?)",
        (task_id, sender, recipient, message_type, content[:20000], status, _now())
    )
    conn.commit()

class WorkflowRequest(BaseModel):
    goal: str = Field(min_length=5, max_length=8000)
    target_count: int = Field(default=20, ge=1, le=100)
    country: str = Field(default="", max_length=100)
    industry: str = Field(default="", max_length=200)

class AgentMessageRequest(BaseModel):
    sender: str = Field(min_length=1, max_length=40)
    recipient: str = Field(min_length=1, max_length=40)
    message_type: str = Field(default="note", max_length=40)
    content: str = Field(min_length=1, max_length=12000)
    task_id: Optional[str] = Field(default=None, max_length=80)

@router.get("/agents")
async def get_agents(authorization: Optional[str] = Header(default=None)):
    _auth(authorization)
    from .main import PROVIDERS
    configured = {}
    for agent in AGENTS:
        p = PROVIDERS.get(agent["id"])
        configured[agent["id"]] = bool(
            p and os.getenv(p["key_env"], "") and
            os.getenv(p["model_env"], p.get("default_model", ""))
        )
    return {"agents": [{**a, "configured": configured[a["id"]]} for a in AGENTS]}

@router.get("/agent-messages")
async def list_agent_messages(task_id: Optional[str] = None, limit: int = 100,
                              authorization: Optional[str] = Header(default=None)):
    _auth(authorization)
    conn = _connect()
    try:
        limit = max(1, min(limit, 300))
        if task_id:
            rows = conn.execute(
                "SELECT * FROM agent_messages WHERE task_id=? ORDER BY id DESC LIMIT ?",
                (task_id, limit)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM agent_messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return {"messages": [dict(r) for r in reversed(rows)]}
    finally:
        conn.close()

@router.post("/agent-messages")
async def send_agent_message(req: AgentMessageRequest,
                             authorization: Optional[str] = Header(default=None)):
    _auth(authorization)
    valid = {a["id"] for a in AGENTS}
    if req.sender not in valid or req.recipient not in valid:
        raise HTTPException(status_code=400, detail="发送方或接收方不是已登记的 AI Agent。")
    conn = _connect()
    try:
        _message(conn, req.task_id, req.sender, req.recipient, req.message_type, req.content)
        return {"ok": True, "message": "消息已写入共享消息总线。"}
    finally:
        conn.close()

@router.get("/tasks")
async def list_tasks(limit: int = 30, authorization: Optional[str] = Header(default=None)):
    _auth(authorization)
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM agent_tasks ORDER BY created_at DESC LIMIT ?",
                            (max(1, min(limit, 100)),)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            if item.get("result_json"):
                try: item["result"] = json.loads(item.pop("result_json"))
                except Exception: item["result"] = None
            else:
                item.pop("result_json", None)
            result.append(item)
        return {"tasks": result}
    finally:
        conn.close()

@router.post("/workflow/run")
async def run_workflow(req: WorkflowRequest, authorization: Optional[str] = Header(default=None)):
    _auth(authorization)
    from .main import PROVIDERS, ask_one
    task_id = str(uuid.uuid4())
    now = _now()
    conn = _connect()
    results = []
    try:
        conn.execute(
            "INSERT INTO agent_tasks(id,goal,status,created_at,updated_at) VALUES(?,?,?,?,?)",
            (task_id, req.goal, "running", now, now)
        )
        conn.commit()
        _message(conn, task_id, "chatgpt", "gemini", "task",
                 f"请研究客户线索。目标：{req.goal}；国家：{req.country or '按任务判断'}；行业：{req.industry or '按任务判断'}；目标数量：{req.target_count}。只输出有依据的信息，无法核实的字段标记为未知。")
        plan = await ask_one(_client(), "chatgpt",
            f"请将以下外贸客户开发任务拆成可执行步骤，并说明客户筛选标准。\n任务：{req.goal}\n国家：{req.country}\n行业：{req.industry}\n数量：{req.target_count}",
            "你是 AI 工作流总指挥。只制定计划，不要编造客户或联系方式。")
        results.append({"agent": "chatgpt", "stage": "任务规划", **plan})
        if plan.get("status") == "success":
            _message(conn, task_id, "chatgpt", "gemini", "plan", plan.get("answer", ""))

        research_prompt = (
            f"请研究并寻找最多 {req.target_count} 家潜在企业。国家：{req.country or '根据任务确定'}；"
            f"行业：{req.industry or '根据任务确定'}；完整目标：{req.goal}。"
            "请尽可能提供企业名称、官网、公开电话、城市、服务范围、证据来源和核实状态。"
            "没有来源支持的资料必须标注未核实；严禁虚构企业、电话号码或网址。"
        )
        _message(conn, task_id, "chatgpt", "gemini", "request", research_prompt)
        research = await ask_one(_client(), "gemini", research_prompt,
            "你是 B2B 企业情报研究员。区分已核实与未核实信息，绝不猜测联系方式。")
        results.append({"agent": "gemini", "stage": "客户研究", **research})
        research_text = research.get("answer", research.get("error", "Gemini 未返回结果。"))
        _message(conn, task_id, "gemini", "deepseek", "customer_leads", research_text,
                 "delivered" if research.get("status") == "success" else "failed")

        copy_prompt = (
            f"根据以下客户研究结果，为合适客户生成个性化的首轮开发话术。"
            f"用户任务：{req.goal}\n客户研究结果：\n{research_text}\n"
            "按客户分别给出联系渠道建议、英文消息和中文对照。不得声称已经联系客户。"
        )
        copy_result = await ask_one(_client(), "deepseek", copy_prompt,
            "你是资深 B2B 外贸销售文案专家。内容自然、简洁、具体，不夸大产品能力。")
        results.append({"agent": "deepseek", "stage": "开发话术", **copy_result})
        copy_text = copy_result.get("answer", copy_result.get("error", "DeepSeek 未返回结果。"))
        _message(conn, task_id, "deepseek", "claude", "review_request", copy_text,
                 "delivered" if copy_result.get("status") == "success" else "failed")

        audit_prompt = (
            f"请审查以下客户研究和开发话术。检查虚构信息、联系方式可信度、行业匹配、"
            f"重复客户、语言质量、合规风险。逐项标记通过/退回/无法核实。\n"
            f"客户研究：\n{research_text}\n开发话术：\n{copy_text}"
        )
        audit = await ask_one(_client(), "claude", audit_prompt,
            "你是严格的质量审查员。宁可标记无法核实，也不要把推测当事实。")
        results.append({"agent": "claude", "stage": "质量审查", **audit})
        audit_text = audit.get("answer", audit.get("error", "Claude 未返回结果。"))
        _message(conn, task_id, "claude", "glm", "error_audit", audit_text,
                 "delivered" if audit.get("status") == "success" else "failed")

        log_prompt = (
            f"请把本次工作流的质量检查结果整理成结构化错误台账：错误类别、问题描述、"
            f"影响、建议修正、是否需要重新核实。没有发现的问题也要记录为通过。\n{audit_text}"
        )
        error_log = await ask_one(_client(), "glm", log_prompt,
            "你是 AI 质量数据管理员。只记录有证据的问题，不得虚构错误。输出清晰的结构化清单。")
        results.append({"agent": "glm", "stage": "错误记录", **error_log})
        _message(conn, task_id, "glm", "chatgpt", "workflow_report",
                 error_log.get("answer", error_log.get("error", "GLM 未返回结果。")))

        crm_prompt = (
            f"请把以下经审查的客户研究结果整理为客户 CRM 导入建议，输出字段："
            f"company_name、country、city、website、phone、industry、fit_reason、verification_status。"
            f"只保留可识别的企业记录，不要编造数据。\n客户研究：\n{research_text}\n"
            f"质量审查：\n{audit_text}"
        )
        crm = await ask_one(_client(), "doubao", crm_prompt,
            "你是 B2B 客户运营专员。规范化客户字段，保留来源和核实状态，拒绝虚构。")
        results.append({"agent": "doubao", "stage": "客户资料整理", **crm})
        _message(conn, task_id, "doubao", "chatgpt", "crm_prepared",
                 crm.get("answer", crm.get("error", "豆包未返回结果。")))

        failed = [r["agent"] for r in results if r.get("status") != "success"]
        final_status = "completed" if not failed else "partial"
        payload = {"task_id": task_id, "status": final_status, "failed_agents": failed, "stages": results,
                   "note": "当前版本完成 AI 协作与资料整理；尚未连接本机浏览器，不会自动登录网站或发送客户消息。"}
        conn.execute("UPDATE agent_tasks SET status=?,updated_at=?,result_json=? WHERE id=?",
                     (final_status, _now(), json.dumps(payload, ensure_ascii=False), task_id))
        conn.commit()
        return payload
    except Exception as exc:
        conn.execute("UPDATE agent_tasks SET status='failed',updated_at=? WHERE id=?", (_now(), task_id))
        conn.commit()
        raise HTTPException(status_code=500, detail=f"工作流执行失败：{str(exc)[:400]}")
    finally:
        conn.close()

def _client():
    # ask_one currently accepts an httpx.AsyncClient; keep a bounded timeout for workflow calls.
    import httpx
    return httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=20.0))
