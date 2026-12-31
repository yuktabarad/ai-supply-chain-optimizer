"""Typed read-only @tool wrappers connecting LangGraph agents to Python/SQL/RAG."""

import json

from langchain_core.tools import tool
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import Alert, Product, Supplier, SupplierProduct
from app.rag.retriever import search_policies
from app.services.forecasting import forecast_sku
from app.services.optimization import get_stock_health
from app.services.risk import calculate_supplier_risk


@tool
def get_open_alerts_tool(severity: str = "") -> str:
    """Fetch open supply-chain alerts from PostgreSQL (optionally filter by severity)."""
    with SessionLocal() as db:
        q = select(Alert).where(Alert.status == "open").order_by(Alert.id.desc())
        if severity:
            q = q.where(Alert.severity == severity.lower())
        rows = db.scalars(q.limit(20)).all()
        data = [
            {
                "id": a.id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "product_id": a.product_id,
                "warehouse_id": a.warehouse_id,
                "supplier_id": a.supplier_id,
                "metric_value": float(a.metric_value) if a.metric_value is not None else None,
                "message": a.message,
            }
            for a in rows
        ]
    return json.dumps(data, indent=2)


@tool
def get_stock_health_tool(
    sku: str = "",
    warehouse_code: str = "",
    sort_by: str = "urgent",
) -> str:
    """Get stock health (days of cover, ROP, EOQ, on_order, next_arrival_date).
    sort_by: 'urgent' (lowest cover), 'low_demand' (lowest avg_daily_demand), or 'overstock' (highest cover).
    """
    with SessionLocal() as db:
        rows = get_stock_health(db, warehouse_code=warehouse_code or None)
        if sku:
            rows = [r for r in rows if r["sku"] == sku.upper()]
        if sort_by == "low_demand":
            rows.sort(key=lambda r: r["avg_daily_demand"])
        elif sort_by == "overstock":
            rows.sort(key=lambda r: r["days_of_cover"], reverse=True)
    return json.dumps(rows[:10], indent=2)


@tool
def get_demand_forecast_tool(sku: str, horizon_days: int = 14) -> str:
    """Forecast next N days of daily demand for a SKU using LightGBM (or 28d MA fallback)."""
    with SessionLocal() as db:
        try:
            fc = forecast_sku(db, sku=sku, horizon_days=horizon_days)
            # Keep payload concise for the LLM context window
            summary = {
                "sku": fc["sku"],
                "product_name": fc["product_name"],
                "model_used": fc["model_used"],
                "model_wape_pct": fc["model_wape_pct"],
                "avg_forecast_daily": fc["avg_forecast_daily"],
                "total_forecast_qty": fc["total_forecast_qty"],
                "horizon_days": horizon_days,
            }
            return json.dumps(summary, indent=2)
        except ValueError as exc:
            return json.dumps({"error": str(exc)})


@tool
def get_supplier_options_tool(sku: str) -> str:
    """Compare all contracted suppliers for a SKU by price, MOQ, lead time, and risk score."""
    with SessionLocal() as db:
        product = db.scalar(select(Product).where(Product.sku == sku.upper()))
        if not product:
            return json.dumps({"error": f"SKU '{sku}' not found."})

        risk_by_id = {r["supplier_id"]: r for r in calculate_supplier_risk(db)}
        contracts = db.execute(
            select(SupplierProduct, Supplier)
            .join(Supplier, Supplier.id == SupplierProduct.supplier_id)
            .where(SupplierProduct.product_id == product.id)
        ).all()

        options = []
        for sp, sup in contracts:
            risk = risk_by_id.get(sup.id, {})
            options.append(
                {
                    "supplier_id": sup.id,
                    "supplier_name": sup.name,
                    "country": sup.country,
                    "is_primary": sp.is_primary,
                    "unit_price": float(sp.unit_price),
                    "moq": sp.moq,
                    "lead_time_days": sp.lead_time_days,
                    "payment_terms": sup.payment_terms,
                    "risk_score": risk.get("risk_score"),
                    "risk_level": risk.get("risk_level"),
                    "on_time_rate_pct": risk.get("on_time_rate_pct"),
                    "defect_rate_pct": risk.get("defect_rate_pct"),
                }
            )
    return json.dumps(options, indent=2)


@tool
def search_policy_docs_tool(query: str) -> str:
    """Search company procurement & inventory policies via pgvector RAG with filename citations."""
    with SessionLocal() as db:
        hits = search_policies(db, query=query, top_k=3)
    return json.dumps(hits, indent=2)


ALL_TOOLS = [
    get_open_alerts_tool,
    get_stock_health_tool,
    get_demand_forecast_tool,
    get_supplier_options_tool,
    search_policy_docs_tool,
]