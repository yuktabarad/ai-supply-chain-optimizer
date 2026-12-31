"""Deterministic inventory optimization formulas (no LLM arithmetic!)."""

import math
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Inventory, Product, Sale, SupplierProduct, Warehouse, POItem, PurchaseOrder

# Standard supply-chain constants
SERVICE_LEVEL_Z_95 = 1.65   # 95% service level (only 5% stockout risk during lead time)
DEFAULT_ORDERING_COST = 50.0  # Fixed admin/shipping cost per PO (S in EOQ formula)
LOOKBACK_DAYS = 90          # Recent window used for current demand rate


def calculate_safety_stock(
    std_daily_demand: float,
    lead_time_days: int,
    z_score: float = SERVICE_LEVEL_Z_95,
) -> float:
    """Extra buffer stock to survive unexpected demand spikes while waiting for a PO."""
    if std_daily_demand <= 0 or lead_time_days <= 0:
        return 0.0
    return round(z_score * std_daily_demand * math.sqrt(lead_time_days), 2)


def calculate_reorder_point(
    avg_daily_demand: float,
    lead_time_days: int,
    safety_stock: float,
) -> float:
    """Stock level that triggers placing a new purchase order."""
    if avg_daily_demand <= 0 or lead_time_days <= 0:
        return round(safety_stock, 2)
    return round(avg_daily_demand * lead_time_days + safety_stock, 2)


def calculate_eoq(
    annual_demand: float,
    holding_cost_per_unit: float,
    ordering_cost: float = DEFAULT_ORDERING_COST,
) -> float:
    """Most cost-effective order quantity balancing ordering vs. storage costs."""
    if annual_demand <= 0 or holding_cost_per_unit <= 0 or ordering_cost <= 0:
        return 0.0
    return round(math.sqrt((2 * annual_demand * ordering_cost) / holding_cost_per_unit), 2)


def calculate_days_of_cover(available_qty: int, avg_daily_demand: float) -> float:
    """How many days current available stock will last at the current sales rate."""
    if available_qty <= 0:
        return 0.0
    if avg_daily_demand <= 0:
        return 999.0  # Very slow / zero recent demand
    return round(available_qty / avg_daily_demand, 1)


def get_abc_classification(db: Session) -> dict[int, str]:
    """Classify products into A (top 80% revenue), B (next 15%), C (bottom 5%)."""
    rows = db.execute(
        select(Sale.product_id, func.sum(Sale.revenue).label("rev"))
        .group_by(Sale.product_id)
        .order_by(func.sum(Sale.revenue).desc())
    ).all()

    total_rev = sum(float(r.rev or 0) for r in rows)
    if total_rev <= 0:
        return {}

    abc_map: dict[int, str] = {}
    running = 0.0
    for r in rows:
        running += float(r.rev or 0)
        share = running / total_rev
        if share <= 0.80:
            abc_map[r.product_id] = "A"
        elif share <= 0.95:
            abc_map[r.product_id] = "B"
        else:
            abc_map[r.product_id] = "C"
    return abc_map


def get_stock_health(
    db: Session,
    warehouse_code: str | None = None,
) -> list[dict[str, Any]]:
    """Compute stock health metrics for every (product, warehouse) inventory row."""
    # Anchor the 90-day lookback to the latest sale date stored in the DB
    max_date: date | None = db.scalar(select(func.max(Sale.order_date)))
    if max_date is None:
        return []
    start_date = max_date - timedelta(days=LOOKBACK_DAYS)

    # 1. Total demand over last 90 days per (product, warehouse)
    recent_totals = db.execute(
        select(
            Sale.product_id,
            Sale.warehouse_id,
            func.sum(Sale.qty).label("total_qty"),
        )
        .where(Sale.order_date >= start_date)
        .group_by(Sale.product_id, Sale.warehouse_id)
    ).all()
    avg_daily_map = {
        (r.product_id, r.warehouse_id): float(r.total_qty) / LOOKBACK_DAYS
        for r in recent_totals
    }

    # 2. Approximate daily demand std dev using SQL STDDEV_SAMP on daily totals
    daily_subq = (
        select(
            Sale.product_id,
            Sale.warehouse_id,
            Sale.order_date,
            func.sum(Sale.qty).label("day_qty"),
        )
        .where(Sale.order_date >= start_date)
        .group_by(Sale.product_id, Sale.warehouse_id, Sale.order_date)
        .subquery()
    )
    std_rows = db.execute(
        select(
            daily_subq.c.product_id,
            daily_subq.c.warehouse_id,
            func.stddev_samp(daily_subq.c.day_qty).label("std_qty"),
        ).group_by(daily_subq.c.product_id, daily_subq.c.warehouse_id)
    ).all()
    std_map = {
        (r.product_id, r.warehouse_id): float(r.std_qty or 0.0)
        for r in std_rows
    }

    # 3. Primary supplier lead time per product (default 7 days if missing)
    sp_rows = db.scalars(
        select(SupplierProduct).order_by(SupplierProduct.is_primary.desc())
    ).all()
    lead_time_map: dict[int, int] = {}
    for sp in sp_rows:
        lead_time_map.setdefault(sp.product_id, sp.lead_time_days)

    # 4. ABC class per product
    abc_map = get_abc_classification(db)

     # 4b. Incoming stock from OPEN purchase orders (prevents double-ordering!)
    open_po_rows = db.execute(
        select(
            POItem.product_id,
            PurchaseOrder.warehouse_id,
            func.sum(POItem.qty_ordered).label("on_order_qty"),
            func.min(PurchaseOrder.expected_date).label("next_arrival_date"),
        )
        .join(PurchaseOrder, PurchaseOrder.id == POItem.purchase_order_id)
        .where(PurchaseOrder.status == "ordered")
        .group_by(POItem.product_id, PurchaseOrder.warehouse_id)
    ).all()
    on_order_map = {
        (r.product_id, r.warehouse_id): (int(r.on_order_qty), r.next_arrival_date.isoformat())
        for r in open_po_rows
    }

    # 5. Fetch inventory joined with product & warehouse
    query = (
        select(Inventory, Product, Warehouse)
        .join(Product, Product.id == Inventory.product_id)
        .join(Warehouse, Warehouse.id == Inventory.warehouse_id)
    )
    if warehouse_code:
        query = query.where(Warehouse.code == warehouse_code.upper())

    results: list[dict[str, Any]] = []
    for inv, prod, wh in db.execute(query).all():
        key = (prod.id, wh.id)
        avg_daily = avg_daily_map.get(key, 0.2)  # fallback matches seed.py
        std_daily = std_map.get(key, avg_daily * 0.3)
        lead_days = lead_time_map.get(prod.id, 7)

        available = max(inv.qty_on_hand - inv.qty_reserved, 0)
        on_order_qty, next_arrival_date = on_order_map.get(key, (0, None))
        days_of_cover = calculate_days_of_cover(available, avg_daily)
        safety_stock = calculate_safety_stock(std_daily, lead_days)
        rop = calculate_reorder_point(avg_daily, lead_days, safety_stock)
        eoq = calculate_eoq(avg_daily * 365, float(prod.holding_cost_per_unit))

        # Simple, explainable health status
        if days_of_cover < lead_days:
            status = "shortage_risk"
        elif available <= rop:
            status = "reorder_now"
        elif days_of_cover > 90:
            status = "overstock"
        else:
            status = "healthy"

        results.append(
            {
                "product_id": prod.id,
                "sku": prod.sku,
                "product_name": prod.name,
                "category": prod.category,
                "abc_class": abc_map.get(prod.id, "C"),
                "warehouse_id": wh.id,
                "warehouse_code": wh.code,
                "qty_on_hand": inv.qty_on_hand,
                "qty_reserved": inv.qty_reserved,
                "available_qty": available,
                "on_order_qty": on_order_qty,
                "next_arrival_date": next_arrival_date,
                "avg_daily_demand": round(avg_daily, 2),
                "lead_time_days": lead_days,
                "days_of_cover": days_of_cover,
                "safety_stock": safety_stock,
                "reorder_point": rop,
                "eoq": eoq,
                "inventory_value": round(inv.qty_on_hand * float(prod.unit_cost), 2),
                "status": status,
            }
        )

    # Show most urgent items first (lowest days of cover)
    results.sort(key=lambda r: r["days_of_cover"])
    return results