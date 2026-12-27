# Standard Reorder Procedure (SOP)

**Policy ID:** POL-SOP-005  
**Effective Date:** January 2026  
**Owner:** Supply Chain Analytics Team  

## 1. Purpose
This Standard Operating Procedure defines the official mathematical formulas and operational guardrails used to calculate replenishment recommendations. Using standardized formulas eliminates guesswork and keeps stock levels auditable.

## 2. Approved Deterministic Formulas
- **Available Stock:** `max(qty_on_hand - qty_reserved, 0)`
- **Days of Cover:** `available_stock ÷ avg_daily_demand` (where `avg_daily_demand` uses the trailing 90-day valid sales window, excluding `CANCELED` and `SUSPECTED_FRAUD` orders).
- **Safety Stock (95% Service Level):** `1.65 × std_daily_demand × √lead_time_days`
  - Protects against ~95% of demand fluctuations during supplier transit time.
- **Reorder Point (ROP):** `(avg_daily_demand × lead_time_days) + safety_stock`
- **Economic Order Quantity (EOQ):** `√((2 × annual_demand × ordering_cost) ÷ holding_cost_per_unit)`
  - Standard fixed ordering cost `S` = **$50.00 per PO**.
  - Annual holding cost `H` = **22% of unit cost**.

## 3. Data Quality Rules
- Historical demand calculations must exclude `CANCELED` and `SUSPECTED_FRAUD` orders.
- Forecasting windows must exclude known structural catalog drops (such as the post-September 2017 catalog shift in the historical dataset).

## 4. AI Agent Governance Rule (Non-Negotiable)
- Automated AI agents (LLMs) are **strictly prohibited** from computing Safety Stock, ROP, EOQ, Days of Cover, or supplier scores in free text.
- Every numerical figure quoted in an AI recommendation must come directly from verified Python/SQL analytics tools, and every recommendation must cite the relevant Policy ID and filename.
- No purchase order may execute automatically without recorded human approval (`approved_by` and `decided_at`).