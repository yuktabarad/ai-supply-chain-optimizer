"""Production demand forecasting (LightGBM + baseline fallback) & retraining pipeline."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.metrics import mean_absolute_error
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import ModelRun, Product, Sale

MODEL_DIR = Path(__file__).resolve().parent.parent.parent / "models_store"
FEATURES = [
    "product_cat",
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    "avg_7",
    "avg_28",
    "day_of_week",
    "month",
    "is_weekend",
]
HOLDOUT_DAYS = 62
MIN_NEW_DAYS = 7
MIN_NEW_ORDERS = 500
DRIFT_WAPE_LIMIT = 25.0


def _wape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    denom = float(np.sum(y_true))
    if denom <= 0:
        return 0.0
    return float(np.sum(np.abs(y_true - y_pred)) / denom * 100.0)


def _load_top_sku_daily(db: Session, top_n: int = 9) -> tuple[pd.DataFrame, list[str]]:
    """Fetch daily SKU sales (all warehouses combined) for the top N SKUs."""
    rows = db.execute(
        select(
            Sale.order_date,
            Sale.product_id,
            Product.sku,
            func.sum(Sale.qty).label("qty"),
        )
        .join(Product, Product.id == Sale.product_id)
        .group_by(Sale.order_date, Sale.product_id, Product.sku)
    ).all()

    if not rows:
        return pd.DataFrame(), []

    df = pd.DataFrame(
        [
            {
                "order_date": r.order_date,
                "product_id": r.product_id,
                "sku": r.sku,
                "qty": float(r.qty),
            }
            for r in rows
        ]
    )
    df["order_date"] = pd.to_datetime(df["order_date"])

    top_skus = (
        df.groupby("sku")["qty"]
        .sum()
        .sort_values(ascending=False)
        .head(top_n)
        .index.tolist()
    )
    sub = df[df["sku"].isin(top_skus)].copy()
    sub = sub.sort_values(["product_id", "order_date"]).reset_index(drop=True)
    return sub, top_skus


def _add_time_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add leak-free past-only lag, rolling, and calendar features."""
    out = df.copy()
    g = out.groupby("product_id")["qty"]
    out["lag_1"] = g.shift(1)
    out["lag_7"] = g.shift(7)
    out["lag_14"] = g.shift(14)
    out["lag_28"] = g.shift(28)
    out["avg_7"] = (
        g.shift(1).groupby(out["product_id"]).rolling(7).mean().reset_index(level=0, drop=True)
    )
    out["avg_28"] = (
        g.shift(1).groupby(out["product_id"]).rolling(28).mean().reset_index(level=0, drop=True)
    )
    out["day_of_week"] = out["order_date"].dt.day_of_week
    out["month"] = out["order_date"].dt.month
    out["is_weekend"] = (out["day_of_week"] >= 5).astype(int)
    return out


def _get_active_run(db: Session) -> ModelRun | None:
    return db.scalar(
        select(ModelRun)
        .where(ModelRun.is_active.is_(True))
        .order_by(ModelRun.id.desc())
    )


def should_retrain(db: Session) -> dict[str, Any]:
    """Check our 3 production retrain triggers: new days, new orders, or drift."""
    active = _get_active_run(db)
    max_date: date | None = db.scalar(select(func.max(Sale.order_date)))
    if max_date is None:
        return {"should_retrain": False, "reason": "No sales data in database."}

    if active is None:
        return {"should_retrain": True, "reason": "No trained model exists yet."}

    new_days = (max_date - active.train_end_date).days
    new_orders = int(
        db.scalar(
            select(func.count(Sale.id)).where(Sale.order_date > active.train_end_date)
        )
        or 0
    )
    drift_hit = float(active.wape) > DRIFT_WAPE_LIMIT

    if new_days >= MIN_NEW_DAYS:
        return {
            "should_retrain": True,
            "reason": f"{new_days} new days of sales arrived (threshold: {MIN_NEW_DAYS}).",
        }
    if new_orders >= MIN_NEW_ORDERS:
        return {
            "should_retrain": True,
            "reason": f"{new_orders} new orders arrived (threshold: {MIN_NEW_ORDERS}).",
        }
    if drift_hit:
        return {
            "should_retrain": True,
            "reason": f"Active model WAPE {active.wape}% exceeded {DRIFT_WAPE_LIMIT}% drift limit.",
        }
    return {
        "should_retrain": False,
        "reason": f"Model up to date ({new_days} new days, {new_orders} new orders, WAPE {active.wape}%).",
    }


def train_and_register_model(db: Session, force: bool = False) -> dict[str, Any]:
    """Train LightGBM forecaster, compare Champion vs Challenger, and log to model_runs."""
    trigger = should_retrain(db)
    if not force and not trigger["should_retrain"]:
        return {"trained": False, "promoted": False, "reason": trigger["reason"]}

    daily, top_skus = _load_top_sku_daily(db)
    if daily.empty:
        return {"trained": False, "promoted": False, "reason": "No sales data available."}

    feat_df = _add_time_features(daily).dropna().copy()
    product_cats = sorted(feat_df["product_id"].unique().tolist())
    feat_df["product_cat"] = pd.Categorical(feat_df["product_id"], categories=product_cats)

    max_dt = feat_df["order_date"].max()
    split_dt = max_dt - pd.Timedelta(days=HOLDOUT_DAYS - 1)
    train_df = feat_df[feat_df["order_date"] < split_dt]
    test_df = feat_df[feat_df["order_date"] >= split_dt]

    model = LGBMRegressor(n_estimators=200, learning_rate=0.05, random_state=42, verbose=-1)
    model.fit(train_df[FEATURES], train_df["qty"])
    preds = np.clip(model.predict(test_df[FEATURES]), 0, None)

    new_wape = round(_wape(test_df["qty"].values, preds), 2)
    new_mae = round(float(mean_absolute_error(test_df["qty"].values, preds)), 2)
    baseline_wape = round(_wape(test_df["qty"].values, test_df["avg_28"].values), 2)

    active = _get_active_run(db)
    new_orders_count = (
        int(
            db.scalar(
                select(func.count(Sale.id)).where(Sale.order_date > active.train_end_date)
            )
            or 0
        )
        if active
        else int(db.scalar(select(func.count(Sale.id))) or 0)
    )

    run_count = int(db.scalar(select(func.count(ModelRun.id))) or 0)
    version = f"v{run_count + 1}"

    # Champion vs. Challenger safety gate
    promoted = active is None or new_wape <= float(active.wape)
    if promoted:
        db.execute(update(ModelRun).values(is_active=False))
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        artifact = {
            "model": model,
            "version": version,
            "features": FEATURES,
            "product_cats": product_cats,
            "top_skus": top_skus,
            "wape": new_wape,
            "mae": new_mae,
        }
        joblib.dump(artifact, MODEL_DIR / "demand_lgbm_active.joblib")
        notes = f"Promoted! Beat baseline 28d MA ({baseline_wape}% -> {new_wape}%)."
    else:
        notes = f"Kept {active.version} ({active.wape}% < challenger {new_wape}%)."

    run = ModelRun(
        model_name="LightGBM",
        version=version,
        train_start_date=feat_df["order_date"].min().date(),
        train_end_date=max_dt.date(),
        new_orders_count=new_orders_count,
        mape=Decimal(str(new_mae)),  # storing MAE here; WAPE is primary accuracy %
        wape=Decimal(str(new_wape)),
        is_active=promoted,
        notes=notes,
    )
    db.add(run)
    db.commit()

    return {
        "trained": True,
        "promoted": promoted,
        "version": version,
        "mae": new_mae,
        "wape": new_wape,
        "baseline_28d_wape": baseline_wape,
        "train_end_date": max_dt.date().isoformat(),
        "notes": notes,
    }


def forecast_sku(db: Session, sku: str, horizon_days: int = 14) -> dict[str, Any]:
    """Forecast next N days for any SKU (LightGBM for top 9, 28d MA fallback otherwise)."""
    sku = sku.upper()
    product = db.scalar(select(Product).where(Product.sku == sku))
    if not product:
        raise ValueError(f"SKU '{sku}' not found.")

    rows = db.execute(
        select(Sale.order_date, func.sum(Sale.qty).label("qty"))
        .where(Sale.product_id == product.id)
        .group_by(Sale.order_date)
        .order_by(Sale.order_date)
    ).all()

    if not rows:
        return {
            "sku": sku,
            "product_name": product.name,
            "model_used": "none",
            "history": [],
            "forecast": [],
            "avg_forecast_daily": 0.0,
            "total_forecast_qty": 0.0,
        }

    # Build clean continuous daily series (fill gaps with 0)
    raw = pd.DataFrame([{"order_date": r.order_date, "qty": float(r.qty)} for r in rows])
    raw["order_date"] = pd.to_datetime(raw["order_date"])
    full_dates = pd.date_range(raw["order_date"].min(), raw["order_date"].max(), freq="D")
    series_df = (
        pd.DataFrame({"order_date": full_dates})
        .merge(raw, on="order_date", how="left")
        .fillna({"qty": 0.0})
    )

    history = [
        {"date": d.date().isoformat(), "actual_qty": round(float(q), 1)}
        for d, q in zip(series_df["order_date"].tail(30), series_df["qty"].tail(30))
    ]

    model_path = MODEL_DIR / "demand_lgbm_active.joblib"
    artifact = joblib.load(model_path) if model_path.exists() else None
    use_lgb = artifact is not None and sku in artifact["top_skus"]

    qty_hist = series_df["qty"].tolist()
    last_date = series_df["order_date"].max()
    band_pct = (artifact["wape"] / 100.0) if (artifact and use_lgb) else 0.25

    forecasts = []
    for step in range(1, horizon_days + 1):
        target_dt = last_date + pd.Timedelta(days=step)
        if use_lgb and len(qty_hist) >= 28:
            row_df = pd.DataFrame(
                [
                    {
                        "lag_1": qty_hist[-1],
                        "lag_7": qty_hist[-7],
                        "lag_14": qty_hist[-14],
                        "lag_28": qty_hist[-28],
                        "avg_7": float(np.mean(qty_hist[-7:])),
                        "avg_28": float(np.mean(qty_hist[-28:])),
                        "day_of_week": target_dt.day_of_week,
                        "month": target_dt.month,
                        "is_weekend": int(target_dt.day_of_week >= 5),
                    }
                ]
            )
            row_df["product_cat"] = pd.Categorical(
                [product.id], categories=artifact["product_cats"]
            )
            pred = max(0.0, float(artifact["model"].predict(row_df[artifact["features"]])[0]))
        else:
            window = qty_hist[-28:] if len(qty_hist) >= 28 else qty_hist
            pred = max(0.0, float(np.mean(window)))

        qty_hist.append(pred)  # recursive step: today's forecast feeds tomorrow's lag_1
        forecasts.append(
            {
                "date": target_dt.date().isoformat(),
                "predicted_qty": round(pred, 2),
                "lower_bound": round(max(0.0, pred * (1 - band_pct)), 2),
                "upper_bound": round(pred * (1 + band_pct), 2),
            }
        )

    total_fc = round(sum(f["predicted_qty"] for f in forecasts), 2)
    return {
        "sku": sku,
        "product_name": product.name,
        "model_used": f"LightGBM {artifact['version']}" if use_lgb else "28-day Moving Avg",
        "model_wape_pct": artifact["wape"] if use_lgb else None,
        "history": history,
        "forecast": forecasts,
        "avg_forecast_daily": round(total_fc / horizon_days, 2),
        "total_forecast_qty": total_fc,
    }