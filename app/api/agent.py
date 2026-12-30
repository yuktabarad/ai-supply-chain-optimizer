"""Agentic AI endpoints: full LangGraph pipeline + tool-calling Q&A chat."""

from typing import Any

from fastapi import APIRouter, HTTPException
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

from app.agents.graph import run_supply_chain_agent
from app.agents.tools import ALL_TOOLS
from app.core.cache import get_cached_json, set_cached_json
from app.core.config import get_settings

router = APIRouter(prefix="/agent", tags=["agent"])

TOOLS_BY_NAME = {t.name: t for t in ALL_TOOLS}


class AnalyzeRequest(BaseModel):
    sku: str = Field(default="", max_length=50)
    warehouse_code: str = Field(default="", max_length=30)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)


@router.post("/analyze")
def analyze_risk(payload: AnalyzeRequest) -> dict[str, Any]:
    """Run the 6-node LangGraph pipeline and save a pending recommendation."""
    result = run_supply_chain_agent(
        sku=payload.sku,
        warehouse_code=payload.warehouse_code,
    )
    response = {
        "run_id": result["run_id"],
        "target_sku": result["target_sku"],
        "warehouse_code": result["warehouse_code"],
        "recommendation_id": result["recommendation_id"],
        "plan": result["plan"],
        "validation_errors": result["validation_errors"],
        "trace": result["trace"],
    }
    # Store full run trace in Redis for 1 hour
    set_cached_json(f"agent:run:{result['run_id']}", response, ttl_seconds=3600)
    return response


@router.get("/runs/{run_id}")
def get_agent_run(run_id: str) -> dict[str, Any]:
    """Fetch reasoning trace and output of a previous agent run from Redis."""
    cached = get_cached_json(f"agent:run:{run_id}")
    if cached is None:
        raise HTTPException(status_code=404, detail=f"Agent run '{run_id}' not found or expired.")
    return cached


@router.post("/chat")
def chat_with_assistant(payload: ChatRequest) -> dict[str, Any]:
    """Answer natural-language supply-chain questions using verified read-only tools."""
    s = get_settings()
    llm = ChatGroq(
        model=s.groq_model, api_key=s.groq_api_key, temperature=0.1
    ).bind_tools(ALL_TOOLS)

    messages: list[Any] = [
        SystemMessage(
            content=(
                "You are a Supply Chain AI Assistant. ALWAYS use the provided tools "
                "to look up stock, forecasts, suppliers, alerts, and company policies. "
                "NEVER invent numbers. Cite policy filenames when referencing rules. "
                "Keep answers clear, concise, and business-focused."
            )
        ),
        HumanMessage(content=payload.question),
    ]

    tools_used: list[str] = []
    # Allow up to 3 tool-calling rounds so the LLM never loops infinitely
    for _ in range(3):
        reply = llm.invoke(messages)
        messages.append(reply)

        if not getattr(reply, "tool_calls", None):
            return {"answer": reply.content, "tools_used": tools_used}

        for tc in reply.tool_calls:
            tool_fn = TOOLS_BY_NAME.get(tc["name"])
            tools_used.append(tc["name"])
            output = tool_fn.invoke(tc["args"]) if tool_fn else f"Unknown tool: {tc['name']}"
            messages.append(ToolMessage(content=str(output), tool_call_id=tc["id"]))

    return {
        "answer": "Reached tool-call limit; please ask a more specific question.",
        "tools_used": tools_used,
    }