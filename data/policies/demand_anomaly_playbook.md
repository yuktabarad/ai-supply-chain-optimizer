# Demand Anomaly & Spike Playbook

**Policy ID:** POL-ANM-008  
**Effective Date:** January 2026  
**Owner:** Demand Planning Team  

## 1. Purpose
Sudden demand spikes or drops can rapidly exhaust safety stock or expose data errors. This playbook explains how automated **z-score anomaly alerts** are triaged so planners react proportionally—neither ignoring real surges nor over-reacting to one-off bulk orders.

## 2. Detection Standard
- An anomaly alert fires whenever a product's daily unit sales jump to a **z-score ≥ 2.5** against its trailing 90-day baseline mean and standard deviation (`z = (today_qty - avg_qty) ÷ std_qty`).
- Alerts record the exact date, observed quantity, baseline average, and z-score for full auditability.

## 3. Triage Procedure (Step-by-Step)
1. **Rule Out Data Issues:** Confirm the spike is not caused by duplicate order-item ingestion, canceled orders, or suspected fraud (`CANCELED` and `SUSPECTED_FRAUD` must always be excluded).
2. **Check Duration (1-Day vs. Sustained):**
   - **Single-day spike (bulk B2B order):** Do **not** permanently raise Reorder Point or Safety Stock. Verify remaining warehouse stock covers normal lead time and close alert as `acknowledged`.
   - **Sustained surge (3+ consecutive elevated days):** Treat as a genuine demand shift. Run an updated SKU forecast and increase temporary safety stock by **15–20%** for Class A SKUs.
3. **Check Forecast Error:** If elevated demand causes recent 14-day WAPE to breach **25%**, escalate to out-of-cycle forecasting model retraining per `model_retraining_policy.md`.

## 4. Approval & Documentation
- Permanent changes to safety stock multipliers above **20%** require **Supply Chain Manager** approval.
- Log the root cause (e.g., holiday promotion, competitor stockout, one-time institutional order) before marking an anomaly alert `resolved`.

## 5. Worked Example
A Class A product normally sells 30 units/day (std dev 6) and suddenly sells 52 units (`z = 3.67`). The planner checks the next two days: if sales return to ~31/day, log it as a one-off spike and hold steady. If sales stay above 45/day for 3 straight days, trigger a forecast refresh and raise safety stock temporarily.