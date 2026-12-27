# Stockout Response Playbook

**Policy ID:** POL-INV-002  
**Effective Date:** January 2026  
**Owner:** Global Inventory Operations  

## 1. Purpose
This playbook defines standardized actions when a product's available stock (`qty_on_hand - qty_reserved`) falls below safe operating thresholds. Its goal is to prevent lost customer revenue and SLA penalties without triggering panic over-ordering.

## 2. Severity Classifications & Triggers
- **Critical Stockout Risk (< 5 days of cover):** Immediate operational emergency. Stock will likely hit zero before standard supplier delivery arrives.
- **High Shortage Risk (5 days ≤ days of cover < supplier lead time):** Projected stockout before standard replenishment arrives unless action is taken today.
- **Reorder Warning (available stock ≤ Reorder Point, days of cover ≥ lead time):** Standard replenishment trigger; follow normal EOQ ordering.

## 3. Step-by-Step Response Procedure
1. **Verify Real Demand:** Pull the latest deterministic forecast and recent 30-day average daily demand from the analytics service. Confirm whether low cover is caused by steady demand or a single one-day bulk spike.
2. **Check Open Purchase Orders:** Confirm whether an in-transit PO is already scheduled to arrive before projected stockout. If overdue, escalate to the supplier for expedited tracking immediately.
3. **Evaluate Internal Warehouse Transfer:** Before placing an emergency external PO, check whether another regional warehouse holds **> 60 days of cover** for the same SKU.
4. **Select Approved Supplier:** If external replenishment is required, choose the lowest-risk approved supplier (never automatically award an urgent stockout PO to a High Risk late supplier).
5. **Size the Order:** Use EOQ or MOQ (whichever is greater) for standard orders; for emergency bridge orders, size strictly to **lead time + 14 days of demand** to avoid creating future overstock.

## 4. Escalation Path
- **Critical Risk:** Notify Supply Chain Manager within 2 hours and log recommendation status as `pending` for priority approval.
- **High Risk:** Review in the daily replenishment standup and resolve within 24 hours.

## 5. Worked Example
`SKU-365` in `EUROPE` drops to **2.0 days of cover** while its primary supplier `Apex Global Freight` has an **80% late rate**. Under this playbook, the agent must flag it as **Critical**, check other warehouses for excess stock, and recommend switching the expedited order to reliable backup supplier `Nordic Supply Co` instead of `Apex`.