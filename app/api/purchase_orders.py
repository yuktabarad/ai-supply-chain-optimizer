"""Closed-loop Purchase Order endpoints: list open/received POs & receive shipments."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.cache import clear_cache_prefix
from app.core.database import get_db
from app.models import Inventory, POItem, Product, PurchaseOrder, Supplier, Warehouse
from app.services.risk import refresh_alerts

router = APIRouter(prefix="/purchase-orders", tags=["purchase-orders"])


class ReceiveItemInput(BaseModel):
    po_item_id: int
    qty_received: int = Field(..., ge=0)
    defect_qty: int = Field(default=0, ge=0)


class ReceivePORequest(BaseModel):
    items: list[ReceiveItemInput] = Field(..., min_length=1)


@router.get("")
def list_purchase_orders(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    q = (
        select(PurchaseOrder, Supplier, Warehouse)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .join(Warehouse, Warehouse.id == PurchaseOrder.warehouse_id)
        .order_by(PurchaseOrder.ordered_date.desc(), PurchaseOrder.id.desc())
    )
    if status:
        q = q.where(PurchaseOrder.status == status)

    rows = db.execute(q.limit(limit)).all()
    output: list[dict[str, Any]] = []
    today = date.today()

    for po, sup, wh in rows:
        item_rows = db.execute(
            select(POItem, Product)
            .join(Product, Product.id == POItem.product_id)
            .where(POItem.purchase_order_id == po.id)
        ).all()
        items = [
            {
                "po_item_id": item.id,
                "sku": prod.sku,
                "product_name": prod.name,
                "qty_ordered": item.qty_ordered,
                "qty_received": item.qty_received,
                "defect_qty": item.defect_qty,
                "unit_price": float(item.unit_price),
            }
            for item, prod in item_rows
        ]
        days_until = (po.expected_date - today).days if po.status == "ordered" else None
        output.append(
            {
                "id": po.id,
                "po_number": po.po_number,
                "supplier_name": sup.name,
                "warehouse_code": wh.code,
                "status": po.status,
                "ordered_date": po.ordered_date.isoformat(),
                "expected_date": po.expected_date.isoformat(),
                "received_date": po.received_date.isoformat() if po.received_date else None,
                "days_until_arrival": days_until,
                "total_cost": float(po.total_cost),
                "items": items,
            }
        )
    return output


@router.post("/{po_id}/receive")
def receive_purchase_order(
    po_id: int,
    payload: ReceivePORequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Receive shipment: quarantine defects, add ONLY good units to stock, refresh risk & alerts."""
    po = db.get(PurchaseOrder, po_id)
    if not po:
        raise HTTPException(status_code=404, detail=f"Purchase order {po_id} not found.")
    if po.received_date is not None:
        raise HTTPException(status_code=400, detail="Purchase order already received.")

    item_map = {item.id: item for item in po.items}
    good_added = 0
    total_defects = 0

    for inp in payload.items:
        item = item_map.get(inp.po_item_id)
        if not item:
            raise HTTPException(
                status_code=400, detail=f"PO item {inp.po_item_id} does not belong to PO {po_id}."
            )
        if inp.defect_qty > inp.qty_received:
            raise HTTPException(
                status_code=400,
                detail=f"defect_qty ({inp.defect_qty}) cannot exceed qty_received ({inp.qty_received}).",
            )

        item.qty_received = inp.qty_received
        item.defect_qty = inp.defect_qty
        good_qty = inp.qty_received - inp.defect_qty
        good_added += good_qty
        total_defects += inp.defect_qty

        # Add ONLY good units to usable warehouse inventory (per defect_and_returns_policy.md)
        inv = db.scalar(
            select(Inventory).where(
                Inventory.product_id == item.product_id,
                Inventory.warehouse_id == po.warehouse_id,
            )
        )
        if inv:
            inv.qty_on_hand += good_qty

    po.received_date = date.today()
    po.status = "late" if po.received_date > po.expected_date else "received"
    db.commit()

    # Clear Redis cache and rebuild alerts so Days of Cover & Supplier Risk update live!
    clear_cache_prefix("analytics:")
    alerts_updated = refresh_alerts(db)

    return {
        "po_id": po.id,
        "po_number": po.po_number,
        "status": po.status,
        "received_date": po.received_date.isoformat(),
        "good_units_added": good_added,
        "defects_quarantined": total_defects,
        "alerts_updated": alerts_updated,
    }