"""Focused 6-node LangGraph multi-agent workflow with deterministic Validator loop."""

import json
import uuid
from decimal import Decimal
from typing import Any, Literal, TypedDict

from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agents.tools import (
    get_demand_forecast_tool,
    get_open_alerts_tool,
    get_stock_health_tool,
    get_supplier_options_tool,
    search_policy_docs_tool,
)
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Product, Recommendation, Warehouse


class PlannedAction(BaseModel):
    """Structured output enforced on Groq LLM (no messy free-text parsing!)."""

    action_type: Literal["reorder", "switch_supplier", "transfer", "discount", "expedite", "monitor"]
    recommended_qty: int = Field(ge=0)
    chosen_supplier_name: str | None = None
    estimated_impact: str
    rationale: str
    policy_citation: str


class AgentState(TypedDict):
    run_id: str
    target_sku: str
    warehouse_code: str
    alert_id: int | None
    alert_summary: str
    stock_data: dict[str, Any]
    forecast_data: dict[str, Any]
    supplier_options: list[dict[str, Any]]
    policy_hits: list[dict[str, Any]]
    plan: dict[str, Any]
    validation_errors: list[str]
    retries: int
    recommendation_id: int | None
    trace: list[str]


def _get_llm() -> ChatGroq:
    s = get_settings()
    return ChatGroq(model=s.groq_model, api_key=s.groq_api_key, temperature=0.1)


def monitor_node(state: AgentState) -> dict[str, Any]:
    """Node 1: Pick the target SKU/warehouse alert (or pull top critical alert)."""
    alerts = json.loads(get_open_alerts_tool.invoke({"severity": "critical"}))
    if not alerts:
        alerts = json.loads(get_open_alerts_tool.invoke({"severity": "high"}))

    sku = state.get("target_sku", "").upper()
    wh = state.get("warehouse_code", "").upper()
    alert_id = None
    summary = f"Investigating {sku or 'top urgent alert'}."

    if sku:
        stock_list = json.loads(
            get_stock_health_tool.invoke({"sku": sku, "warehouse_code": wh})
        )
    else:
        stock_list = json.loads(get_stock_health_tool.invoke({}))
        if stock_list:
            sku = stock_list[0]["sku"]
            wh = stock_list[0]["warehouse_code"]

    stock_data = stock_list[0] if stock_list else {}
    if not wh and stock_data:
        wh = stock_data.get("warehouse_code", "")

    for a in alerts:
        if sku and sku in a["message"]:
            alert_id = a["id"]
            summary = a["message"]
            break

    trace = state.get("trace", []) + [
        f"Monitor: Selected {sku} @ {wh} (status: {stock_data.get('status', 'unknown')}, "
        f"days of cover: {stock_data.get('days_of_cover')})."
    ]
    return {
        "target_sku": sku,
        "warehouse_code": wh,
        "alert_id": alert_id,
        "alert_summary": summary,
        "stock_data": stock_data,
        "trace": trace,
    }


def demand_node(state: AgentState) -> dict[str, Any]:
    """Node 2: Call deterministic forecast tool (LightGBM for top 9 SKUs, 28d MA fallback)."""
    fc = json.loads(
        get_demand_forecast_tool.invoke({"sku": state["target_sku"], "horizon_days": 14})
    )
    msg = (
        f"Demand: {fc.get('model_used')} forecasts {fc.get('avg_forecast_daily')} units/day "
        f"({fc.get('total_forecast_qty')} over 14d)."
    )
    return {"forecast_data": fc, "trace": state["trace"] + [msg]}


def supplier_node(state: AgentState) -> dict[str, Any]:
    """Node 3: Compare all approved suppliers by price, MOQ, lead time, and risk."""
    options = json.loads(get_supplier_options_tool.invoke({"sku": state["target_sku"]}))
    if isinstance(options, dict) and "error" in options:
        options = []
    names = [f"{o['supplier_name']} ({o['risk_level']})" for o in options]
    msg = f"Supplier: Compared {len(options)} option(s): {', '.join(names) or 'none'}."
    return {"supplier_options": options, "trace": state["trace"] + [msg]}


def policy_node(state: AgentState) -> dict[str, Any]:
    """Node 4: Retrieve relevant procurement SOPs from PostgreSQL pgvector (RAG)."""
    status = state["stock_data"].get("status", "shortage")
    query = (
        f"{status} response approval threshold MOQ high risk supplier switching "
        f"for {state['target_sku']}"
    )
    hits = json.loads(search_policy_docs_tool.invoke({"query": query}))
    files = sorted({h["source_file"] for h in hits})
    msg = f"Policy (RAG): Retrieved {len(hits)} chunks from {', '.join(files)}."
    return {"policy_hits": hits, "trace": state["trace"] + [msg]}


def planner_node(state: AgentState) -> dict[str, Any]:
    """Node 5: Groq LLM synthesizes verified facts into a structured action plan."""
    llm = _get_llm().with_structured_output(PlannedAction)
    feedback = ""
    if state.get("validation_errors"):
        feedback = (
            "\nPREVIOUS PLAN FAILED VALIDATION — FIX ALL ISSUES:\n- "
            + "\n- ".join(state["validation_errors"])
        )

    prompt = f"""You are a senior supply-chain planner. Recommend ONE concrete action.
STRICT RULES:
- Use ONLY the verified numbers below (never invent stock counts, prices, or lead times).
- If ordering from a supplier, pick the lowest-risk approved supplier (avoid 'high' risk if a safer option exists).
- Respect MOQ and cite the exact policy filename(s) in policy_citation (e.g. 'stockout_playbook.md, procurement_approval_policy.md').
- If status is 'overstock', recommend 'discount' or 'transfer' with qty 0.
- Do NOT calculate total PO cost or approval tier in your head; describe the order quantity and supplier choice, and let the Validator append the exact cost and approval tier.
- NEVER copy order quantities from policy worked examples; always calculate order need from stock_data (reorder_point, eoq) and forecast_data.
{feedback}

ALERT: {state['alert_summary']}
STOCK HEALTH: {json.dumps(state['stock_data'])}
FORECAST (14d): {json.dumps(state['forecast_data'])}
SUPPLIER OPTIONS: {json.dumps(state['supplier_options'])}
RETRIEVED POLICIES: {json.dumps([{'source': h['source_file'], 'text': h['content']} for h in state['policy_hits']])}
"""
    planned: PlannedAction = llm.invoke(prompt)
    plan_dict = planned.model_dump()
    msg = (
        f"Planner: Proposed '{plan_dict['action_type']}' "
        f"(qty: {plan_dict['recommended_qty']}, supplier: {plan_dict['chosen_supplier_name']})."
    )
    return {"plan": plan_dict, "trace": state["trace"] + [msg]}


def validator_node(state: AgentState) -> dict[str, Any]:
    """Node 6: Deterministic Critic checks MOQ, risk policy, and citations."""
    plan = state["plan"]
    errors: list[str] = []
    options = state["supplier_options"]
    action = plan["action_type"]

    if not plan.get("policy_citation", "").strip():
        errors.append("Missing policy_citation filename.")

    if action in ("reorder", "switch_supplier", "expedite") and options:
        chosen = next(
            (o for o in options if o["supplier_name"] == plan.get("chosen_supplier_name")),
            None,
        )
        if not chosen:
            valid_names = [o["supplier_name"] for o in options]
            errors.append(f"Chosen supplier must be one of: {valid_names}.")
        else:
            if plan["recommended_qty"] < chosen["moq"]:
                errors.append(
                    f"recommended_qty ({plan['recommended_qty']}) is below MOQ ({chosen['moq']})."
                )
            has_safer = any(o["risk_level"] in ("low", "medium") for o in options)
            if chosen["risk_level"] == "high" and has_safer:
                errors.append(
                    f"Cannot pick high-risk supplier '{chosen['supplier_name']}' when a low/medium-risk backup exists."
                )

    retries = state.get("retries", 0) + (1 if errors else 0)
    status_txt = "PASSED" if not errors else f"FAILED ({len(errors)} issue(s), retry {retries}/2)"
    return {
        "validation_errors": errors,
        "retries": retries,
        "trace": state["trace"] + [f"Validator: {status_txt}"],
    }


def _route_after_validation(state: AgentState) -> str:
    if state["validation_errors"] and state["retries"] < 2:
        return "planner"
    return "save"


def save_node(state: AgentState) -> dict[str, Any]:
    """Persist validated recommendation as 'pending' for human approval."""
    plan = state["plan"]
    options = state["supplier_options"]
    chosen = next(
        (o for o in options if o["supplier_name"] == plan.get("chosen_supplier_name")),
        None,
    )
    est_cost = None
    if chosen and plan["recommended_qty"] > 0:
        est_cost = Decimal(f"{round(chosen['unit_price'] * plan['recommended_qty'], 2):.2f}")

    # Deterministic approval tier (never trust LLM mental arithmetic!)
    if est_cost is not None:
        if est_cost < Decimal("2500"):
            tier = "Tier 1 (Inventory Planner / Warehouse Lead)"
        elif est_cost <= Decimal("10000"):
            tier = "Tier 2 (Supply Chain Manager)"
        else:
            tier = "Tier 3 (Supply Chain Manager + Finance Director dual sign-off)"
        rationale_final = (
            f"{plan['rationale']} "
            f"[Verified Cost: ${est_cost:,.2f} -> {tier} per procurement_approval_policy.md]"
        )
    else:
        rationale_final = plan["rationale"]

    with SessionLocal() as db:
        prod = db.query(Product).filter(Product.sku == state["target_sku"]).first()
        wh = db.query(Warehouse).filter(Warehouse.code == state["warehouse_code"]).first()
        rec = Recommendation(
            alert_id=state["alert_id"],
            product_id=prod.id if prod else None,
            warehouse_id=wh.id if wh else None,
            supplier_id=chosen["supplier_id"] if chosen else None,
            action_type=plan["action_type"],
            recommended_qty=plan["recommended_qty"],
            estimated_cost=est_cost,
            estimated_impact=plan["estimated_impact"],
            rationale=rationale_final,
            policy_citation=plan["policy_citation"],
            agent_run_id=state["run_id"],
            status="pending",
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        rec_id = rec.id

    msg = f"Saved: Recommendation #{rec_id} stored as 'pending' for human approval."
    return {"recommendation_id": rec_id, "trace": state["trace"] + [msg]}


def build_agent_graph():
    """Compile the LangGraph multi-agent workflow."""
    graph = StateGraph(AgentState)
    graph.add_node("monitor", monitor_node)
    graph.add_node("demand", demand_node)
    graph.add_node("supplier", supplier_node)
    graph.add_node("policy", policy_node)
    graph.add_node("planner", planner_node)
    graph.add_node("validator", validator_node)
    graph.add_node("save", save_node)

    graph.add_edge(START, "monitor")
    graph.add_edge("monitor", "demand")
    graph.add_edge("demand", "supplier")
    graph.add_edge("supplier", "policy")
    graph.add_edge("policy", "planner")
    graph.add_edge("planner", "validator")
    graph.add_conditional_edges(
        "validator",
        _route_after_validation,
        {"planner": "planner", "save": "save"},
    )
    graph.add_edge("save", END)
    return graph.compile()


def run_supply_chain_agent(sku: str = "", warehouse_code: str = "") -> dict[str, Any]:
    """Run the full 6-node pipeline and return trace + saved recommendation."""
    compiled = build_agent_graph()
    initial_state: AgentState = {
        "run_id": f"run-{uuid.uuid4().hex[:8]}",
        "target_sku": sku.upper() if sku else "",
        "warehouse_code": warehouse_code.upper() if warehouse_code else "",
        "alert_id": None,
        "alert_summary": "",
        "stock_data": {},
        "forecast_data": {},
        "supplier_options": [],
        "policy_hits": [],
        "plan": {},
        "validation_errors": [],
        "retries": 0,
        "recommendation_id": None,
        "trace": [],
    }
    return compiled.invoke(initial_state)