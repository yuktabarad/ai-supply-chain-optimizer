from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.cache import clear_cache_prefix, get_cached_json, set_cached_json
from app.core.database import get_db
from app.services.forecasting import forecast_sku, should_retrain, train_and_register_model
from app.services.optimization import get_stock_health
from app.services.risk import calculate_supplier_risk, detect_sales_anomalies, refresh_alerts

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/stock-health")
def stock_health(
    warehouse: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cache_key = f"analytics:stock-health:{warehouse or 'all'}:{status or 'all'}"
    cached = get_cached_json(cache_key)
    if cached is not None:
        return {"cached": True, **cached}

    rows = get_stock_health(db, warehouse_code=warehouse)
    if status:
        rows = [r for r in rows if r["status"] == status]

    payload = {"count": len(rows), "items": rows}
    set_cached_json(cache_key, payload, ttl_seconds=300)  # 5 min TTL
    return {"cached": False, **payload}


@router.get("/forecast/{sku}")
def get_forecast(
    sku: str,
    horizon_days: int = Query(default=14, ge=1, le=60),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cache_key = f"analytics:forecast:{sku.upper()}:{horizon_days}"
    cached = get_cached_json(cache_key)
    if cached is not None:
        return {"cached": True, **cached}

    try:
        data = forecast_sku(db, sku=sku, horizon_days=horizon_days)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    set_cached_json(cache_key, data, ttl_seconds=600)  # 10 min TTL
    return {"cached": False, **data}


@router.get("/supplier-risk")
def supplier_risk(db: Session = Depends(get_db)) -> dict[str, Any]:
    cache_key = "analytics:supplier-risk"
    cached = get_cached_json(cache_key)
    if cached is not None:
        return {"cached": True, **cached}

    rows = calculate_supplier_risk(db)
    payload = {"count": len(rows), "suppliers": rows}
    set_cached_json(cache_key, payload, ttl_seconds=600)  # 10 min TTL
    return {"cached": False, **payload}


@router.get("/anomalies")
def sales_anomalies(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = detect_sales_anomalies(db)
    return {"count": len(rows), "anomalies": rows}


@router.post("/alerts/refresh")
def trigger_alert_refresh(db: Session = Depends(get_db)) -> dict[str, Any]:
    created = refresh_alerts(db)
    clear_cache_prefix("analytics:")
    return {"status": "refreshed", "created": created}


@router.get("/model-status")
def model_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    return should_retrain(db)


@router.post("/retrain")
def retrain_model(
    force: bool = False,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = train_and_register_model(db, force=force)
    if result.get("promoted"):
        clear_cache_prefix("analytics:forecast:")
    return result