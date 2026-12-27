from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.cache import clear_cache_prefix
from app.core.database import get_db
from app.models import Inventory, Product, Sale, Supplier, Warehouse
from app.schemas.supply_chain import SaleCreate

router = APIRouter(tags=["catalog"])


@router.get("/products")
def list_products(
    category: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    q = select(Product).order_by(Product.sku)
    if category:
        q = q.where(Product.category == category)
    rows = db.scalars(q.offset(offset).limit(limit)).all()
    return [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "department": p.department,
            "unit_price": float(p.unit_price),
            "unit_cost": float(p.unit_cost),
            "holding_cost_per_unit": float(p.holding_cost_per_unit),
        }
        for p in rows
    ]


@router.get("/inventory")
def list_inventory(
    warehouse: str | None = None,
    sku: str | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    q = (
        select(Inventory, Product, Warehouse)
        .join(Product, Product.id == Inventory.product_id)
        .join(Warehouse, Warehouse.id == Inventory.warehouse_id)
    )
    if warehouse:
        q = q.where(Warehouse.code == warehouse.upper())
    if sku:
        q = q.where(Product.sku == sku.upper())
    return [
        {
            "sku": p.sku,
            "product_name": p.name,
            "warehouse_code": w.code,
            "qty_on_hand": inv.qty_on_hand,
            "qty_reserved": inv.qty_reserved,
            "available_qty": max(inv.qty_on_hand - inv.qty_reserved, 0),
            "updated_at": inv.updated_at.isoformat(),
        }
        for inv, p, w in db.execute(q).all()
    ]


@router.get("/suppliers")
def list_suppliers(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(select(Supplier).order_by(Supplier.name)).all()
    return [
        {
            "id": s.id,
            "name": s.name,
            "country": s.country,
            "rating": float(s.rating),
            "payment_terms": s.payment_terms,
            "is_active": s.is_active,
        }
        for s in rows
    ]


@router.post("/sales", status_code=201)
def ingest_sale(payload: SaleCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Incremental idempotent sale ingestion (skips duplicates, updates stock, clears cache)."""
    existing = db.scalar(
        select(Sale.id).where(Sale.external_order_item_id == payload.external_order_item_id)
    )
    if existing is not None:
        return {
            "status": "duplicate_skipped",
            "external_order_item_id": payload.external_order_item_id,
        }

    product = db.scalar(select(Product).where(Product.sku == payload.sku.upper()))
    if not product:
        raise HTTPException(status_code=404, detail=f"SKU '{payload.sku}' not found.")

    wh = db.scalar(select(Warehouse).where(Warehouse.code == payload.warehouse_code.upper()))
    if not wh:
        raise HTTPException(
            status_code=404, detail=f"Warehouse '{payload.warehouse_code}' not found."
        )

    sale = Sale(
        external_order_id=payload.external_order_id,
        external_order_item_id=payload.external_order_item_id,
        order_date=payload.order_date,
        product_id=product.id,
        warehouse_id=wh.id,
        qty=payload.qty,
        revenue=payload.revenue,
        discount=payload.discount,
        profit=payload.profit,
        shipping_mode=payload.shipping_mode,
        scheduled_shipping_days=payload.scheduled_shipping_days,
        actual_shipping_days=payload.actual_shipping_days,
        late_delivery_risk=payload.late_delivery_risk,
        order_status=payload.order_status,
        delivery_status=payload.delivery_status,
    )
    db.add(sale)

    # Reduce warehouse stock automatically (floor at 0 so stock never goes negative)
    inv = db.scalar(
        select(Inventory).where(
            Inventory.product_id == product.id,
            Inventory.warehouse_id == wh.id,
        )
    )
    if inv:
        inv.qty_on_hand = max(inv.qty_on_hand - payload.qty, 0)

    db.commit()
    clear_cache_prefix("analytics:")  # Fresh numbers on next dashboard load!

    return {
        "status": "created",
        "external_order_item_id": payload.external_order_item_id,
        "sku": product.sku,
        "warehouse_code": wh.code,
        "new_qty_on_hand": inv.qty_on_hand if inv else None,
    }