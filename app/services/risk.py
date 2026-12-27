"""Deterministic supplier risk scoring, anomaly detection, and alert generation."""

import statistics
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Alert, POItem, PurchaseOrder, Sale, Supplier, SupplierProduct
from app.services.optimization import get_stock_health


def calculate_supplier_risk(db: Session) -> list[dict[str, Any]]:
    """Score every supplier from 0 (very safe) to 100 (very risky)."""
    suppliers = db.scalars(select(Supplier).order_by(Supplier.name)).all()

    # Count how many suppliers supply each product (to spot single-sourced SKUs)
    all_sp = db.scalars(select(SupplierProduct)).all()
    suppliers_per_product: dict[int, int] = {}
    products_by_supplier: dict[int, list[int]] = {}
    for sp in all_sp:
        suppliers_per_product[sp.product_id] = suppliers_per_product.get(sp.product_id, 0) + 1
        products_by_supplier.setdefault(sp.supplier_id, []).append(sp.product_id)

    results: list[dict[str, Any]] = []
    for sup in suppliers:
        # Only evaluate completed POs (open POs haven't arrived yet)
        pos = db.scalars(
            select(PurchaseOrder).where(
                PurchaseOrder.supplier_id == sup.id,
                PurchaseOrder.received_date.is_not(None),
            )
        ).all()

        total_pos = len(pos)
        if total_pos > 0:
            delays = [(po.received_date - po.expected_date).days for po in pos if po.received_date]
            late_count = sum(1 for d in delays if d > 0)
            late_rate = late_count / total_pos
            avg_delay = sum(max(d, 0) for d in delays) / total_pos
        else:
            late_count, late_rate, avg_delay = 0, 0.0, 0.0

        # Quality / defect rate across all received PO items
        po_ids = [po.id for po in pos]
        if po_ids:
            totals = db.execute(
                select(
                    func.coalesce(func.sum(POItem.qty_received), 0),
                    func.coalesce(func.sum(POItem.defect_qty), 0),
                ).where(POItem.purchase_order_id.in_(po_ids))
            ).one()
            qty_rec, qty_def = int(totals[0]), int(totals[1])
            defect_rate = (qty_def / qty_rec) if qty_rec > 0 else 0.0
        else:
            qty_rec, qty_def, defect_rate = 0, 0, 0.0

        # Single-source dependency (products with ONLY this supplier)
        sup_prods = products_by_supplier.get(sup.id, [])
        single_source_count = sum(1 for pid in sup_prods if suppliers_per_product.get(pid, 0) == 1)
        single_source_share = (single_source_count / len(sup_prods)) if sup_prods else 0.0

        # Weighted 0–100 score (40 + 20 + 25 + 15 = 100 max)
        late_pts = min(late_rate * 40.0, 40.0)
        delay_pts = min((avg_delay / 7.0) * 20.0, 20.0)
        defect_pts = min((defect_rate / 0.15) * 25.0, 25.0)
        dep_pts = min(single_source_share * 15.0, 15.0)
        risk_score = round(late_pts + delay_pts + defect_pts + dep_pts, 1)

        # Single-factor overrides: extreme lateness or defect rate is ALWAYS risky!
        if risk_score >= 55 or defect_rate >= 0.10 or late_rate >= 0.60:
            risk_level = "high"
        elif risk_score >= 25 or defect_rate >= 0.05 or late_rate >= 0.30:
            risk_level = "medium"
        else:
            risk_level = "low"

        results.append(
            {
                "supplier_id": sup.id,
                "name": sup.name,
                "country": sup.country,
                "rating": float(sup.rating),
                "payment_terms": sup.payment_terms,
                "completed_pos": total_pos,
                "late_pos": late_count,
                "on_time_rate_pct": round((1 - late_rate) * 100, 1),
                "avg_delay_days": round(avg_delay, 2),
                "defect_rate_pct": round(defect_rate * 100, 2),
                "single_source_skus": single_source_count,
                "risk_score": risk_score,
                "risk_level": risk_level,
            }
        )

    # Highest risk suppliers first
    results.sort(key=lambda r: r["risk_score"], reverse=True)
    return results


def detect_sales_anomalies(
    db: Session,
    recent_days: int = 30,
    z_threshold: float = 2.5,
) -> list[dict[str, Any]]:
    """Flag recent days where a product's daily sales jumped abnormally high (z-score)."""
    max_date: date | None = db.scalar(select(func.max(Sale.order_date)))
    if max_date is None:
        return []

    history_start = max_date - timedelta(days=120)
    recent_start = max_date - timedelta(days=recent_days)

    rows = db.execute(
        select(Sale.product_id, Sale.order_date, func.sum(Sale.qty).label("qty"))
        .where(Sale.order_date >= history_start)
        .group_by(Sale.product_id, Sale.order_date)
    ).all()

    by_product: dict[int, list[tuple[date, float]]] = {}
    for r in rows:
        by_product.setdefault(r.product_id, []).append((r.order_date, float(r.qty)))

    anomalies: list[dict[str, Any]] = []
    for prod_id, series in by_product.items():
        baseline = [q for d, q in series if d < recent_start]
        if len(baseline) < 15:
            continue
        mean_q = statistics.mean(baseline)
        std_q = statistics.stdev(baseline)
        if std_q <= 0:
            continue

        for d, q in series:
            if d >= recent_start:
                z = (q - mean_q) / std_q
                if z >= z_threshold:
                    anomalies.append(
                        {
                            "product_id": prod_id,
                            "order_date": d.isoformat(),
                            "qty": int(q),
                            "baseline_avg": round(mean_q, 1),
                            "z_score": round(z, 2),
                        }
                    )

    anomalies.sort(key=lambda a: a["z_score"], reverse=True)
    return anomalies[:15]  # Top 15 sharpest spikes


def refresh_alerts(db: Session) -> dict[str, int]:
    """Rebuild open alerts from latest inventory, supplier risk, and sales anomalies."""
    # Clear old OPEN alerts so re-running never duplicates them
    db.execute(delete(Alert).where(Alert.status == "open"))

    created = {"shortage": 0, "overstock": 0, "supplier_risk": 0, "demand_spike": 0}

    # 1. Shortage & Overstock alerts
    for item in get_stock_health(db):
        if item["status"] == "shortage_risk":
            sev = "critical" if item["days_of_cover"] < 5 else "high"
            db.add(
                Alert(
                    alert_type="shortage",
                    severity=sev,
                    product_id=item["product_id"],
                    warehouse_id=item["warehouse_id"],
                    metric_value=Decimal(str(item["days_of_cover"])),
                    message=(
                        f"{item['sku']} ({item['product_name']}) in {item['warehouse_code']} "
                        f"has only {item['days_of_cover']} days of cover "
                        f"(lead time: {item['lead_time_days']}d, ROP: {item['reorder_point']})."
                    ),
                    status="open",
                )
            )
            created["shortage"] += 1
        elif item["status"] == "overstock":
            db.add(
                Alert(
                    alert_type="overstock",
                    severity="medium",
                    product_id=item["product_id"],
                    warehouse_id=item["warehouse_id"],
                    metric_value=Decimal(str(item["days_of_cover"])),
                    message=(
                        f"{item['sku']} ({item['product_name']}) in {item['warehouse_code']} "
                        f"has {item['days_of_cover']} days of cover "
                        f"(value tied up: ${item['inventory_value']:,.2f})."
                    ),
                    status="open",
                )
            )
            created["overstock"] += 1

    # 2. Supplier risk alerts (high & medium)
    for sup in calculate_supplier_risk(db):
        if sup["risk_level"] in ("high", "medium"):
            sev = "high" if sup["risk_level"] == "high" else "medium"
            db.add(
                Alert(
                    alert_type="supplier_risk",
                    severity=sev,
                    supplier_id=sup["supplier_id"],
                    metric_value=Decimal(str(sup["risk_score"])),
                    message=(
                        f"Supplier {sup['name']} risk score is {sup['risk_score']}/100 "
                        f"(on-time: {sup['on_time_rate_pct']}%, "
                        f"avg delay: {sup['avg_delay_days']}d, "
                        f"defects: {sup['defect_rate_pct']}%)."
                    ),
                    status="open",
                )
            )
            created["supplier_risk"] += 1

    # 3. Demand spike anomaly alerts
    for spike in detect_sales_anomalies(db):
        db.add(
            Alert(
                alert_type="demand_spike",
                severity="medium",
                product_id=spike["product_id"],
                metric_value=Decimal(str(spike["z_score"])),
                message=(
                    f"Demand spike on {spike['order_date']}: sold {spike['qty']} units "
                    f"vs normal avg {spike['baseline_avg']} (z-score: {spike['z_score']})."
                ),
                status="open",
            )
        )
        created["demand_spike"] += 1

    db.commit()
    return created