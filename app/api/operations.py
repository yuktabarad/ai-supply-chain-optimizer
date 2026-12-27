from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Alert, Recommendation
from app.schemas.supply_chain import AlertStatusUpdate, RecommendationDecision

router = APIRouter(tags=["operations"])


@router.get("/alerts")
def list_alerts(
    status: str | None = None,
    alert_type: str | None = None,
    severity: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    q = select(Alert).order_by(Alert.created_at.desc())
    if status:
        q = q.where(Alert.status == status)
    if alert_type:
        q = q.where(Alert.alert_type == alert_type)
    if severity:
        q = q.where(Alert.severity == severity)
    rows = db.scalars(q.limit(limit)).all()
    return [
        {
            "id": a.id,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "product_id": a.product_id,
            "warehouse_id": a.warehouse_id,
            "supplier_id": a.supplier_id,
            "metric_value": float(a.metric_value) if a.metric_value is not None else None,
            "message": a.message,
            "status": a.status,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.patch("/alerts/{alert_id}")
def update_alert_status(
    alert_id: int,
    payload: AlertStatusUpdate,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    alert = db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")

    alert.status = payload.status
    db.commit()
    return {"id": alert.id, "status": alert.status}


@router.get("/recommendations")
def list_recommendations(
    status: str | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    q = select(Recommendation).order_by(Recommendation.created_at.desc())
    if status:
        q = q.where(Recommendation.status == status)
    rows = db.scalars(q).all()
    return [
        {
            "id": r.id,
            "alert_id": r.alert_id,
            "product_id": r.product_id,
            "warehouse_id": r.warehouse_id,
            "supplier_id": r.supplier_id,
            "action_type": r.action_type,
            "recommended_qty": r.recommended_qty,
            "estimated_cost": float(r.estimated_cost) if r.estimated_cost is not None else None,
            "estimated_impact": r.estimated_impact,
            "rationale": r.rationale,
            "policy_citation": r.policy_citation,
            "agent_run_id": r.agent_run_id,
            "status": r.status,
            "approved_by": r.approved_by,
            "created_at": r.created_at.isoformat(),
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
        }
        for r in rows
    ]


@router.patch("/recommendations/{rec_id}")
def decide_recommendation(
    rec_id: int,
    payload: RecommendationDecision,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rec = db.get(Recommendation, rec_id)
    if not rec:
        raise HTTPException(status_code=404, detail=f"Recommendation {rec_id} not found.")

    rec.status = payload.status
    rec.approved_by = payload.approved_by
    rec.decided_at = datetime.now(timezone.utc)
    db.commit()
    return {
        "id": rec.id,
        "status": rec.status,
        "approved_by": rec.approved_by,
        "decided_at": rec.decided_at.isoformat(),
    }