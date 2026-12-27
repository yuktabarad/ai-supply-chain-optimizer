# Forecasting Model Governance & Retraining Policy

**Policy ID:** POL-ML-012  
**Effective Date:** January 2026  
**Owner:** Data Science & AI Platform Engineering  

## 1. Purpose
Demand forecasting models degrade over time as customer preferences, trends, and seasonality evolve (model drift). This policy defines when the production LightGBM forecasting model must be evaluated for retraining, how candidate models are tested, and how auditability is preserved.

## 2. Retraining Triggers (Automated Checks)
The `should_retrain()` governance check evaluates three conditions against the latest active row in the `model_runs` table:
1. **Schedule / Freshness Trigger:** At least **7 new days** of valid sales data have arrived since `train_end_date` (weekly cadence).
2. **Volume Trigger:** At least **500 new valid order line items** have been ingested since the last training run.
3. **Drift / Accuracy Override:** Active model holdout **WAPE exceeds 25.0%**, triggering immediate out-of-cycle retraining without waiting for the weekly schedule.

Manual retraining may also be invoked via `POST /analytics/retrain?force=true` during approved testing or post-incident reviews.

## 3. Evaluation & Data Hygiene Standards
- Always use a **time-based holdout split** (most recent 62 days as test set)—random shuffling is strictly forbidden for time-series forecasting.
- All lag and rolling features must use past-only values (`.shift(1)` or greater) to prevent data leakage.
- Primary evaluation metric is **WAPE (%)** because raw MAPE breaks on zero-sale days. Report **MAE** alongside WAPE and compare against the **28-day Moving Average baseline**.

## 4. Champion vs. Challenger Promotion Gate
- A newly trained model (`challenger`) may replace the currently active model (`champion`) **only if** `challenger_wape ≤ champion_wape`.
- If the challenger performs worse, keep the active champion untouched, save the run record with `is_active = false`, and document the comparison in `model_runs.notes`.

## 5. Transparency & Fallback
- Continuous high-volume A-Class SKUs use the active **LightGBM** model; lower-volume or newly added SKUs transparently fall back to the **28-day Moving Average** until sufficient daily history accumulates.
- Every forecast response must disclose `model_used` and `model_wape_pct`.