# ABC Inventory Classification Policy

**Policy ID:** POL-INV-009  
**Effective Date:** January 2026  
**Owner:** Inventory Strategy & Planning  

## 1. Purpose
Not all 87 active SKUs contribute equally to company revenue. Managing slow-moving low-value accessories with the same rigor as flagship products wastes planner time and capital. ABC classification applies the **Pareto Principle (80/15/5)** to focus effort where revenue impact is highest.

## 2. Classification Rules (Based on Historical Valid Revenue)
- **Class A (Top 80% of Revenue):** Core flagship SKUs (high turnover, high business impact).
  - *Review cadence:* **Daily** stock-health monitoring and automated alerting.
  - *Service level target:* **95%** (`z = 1.65`) safety stock buffer.
  - *Supplier rule:* Mandatory dual-sourcing (at least 2 approved suppliers).
- **Class B (Next 15% of Revenue):** Moderate-impact supporting SKUs.
  - *Review cadence:* **Weekly** stock-health review.
  - *Service level target:* **90–95%** safety stock; standard EOQ replenishment.
  - *Supplier rule:* Maintain backup vendor quotation annually.
- **Class C (Bottom 5% of Revenue):** Slow-moving or low-value tail SKUs.
  - *Review cadence:* **Monthly** review (focus on preventing dead stock).
  - *Service level target:* **85%** lean buffer; avoid large MOQ commitments.
  - *Overstock caution:* Do not reorder Class C items above 60 days of cover.

## 3. Reclassification & Exception Handling
- ABC classes are recalculated automatically inside the optimization service whenever revenue mix shifts meaningfully (recommended quarterly review).
- A **Class C** item may be temporarily upgraded to **Class A handling** if it is a newly launched product, a required replacement part, or bundled with a flagship Class A product.

## 4. Worked Example
Top products such as `SKU-365` (*Perfect Fitness Perfect Rip Deck*) generate the majority of daily units and revenue, earning **Class A** priority. A 2-day shortage on `SKU-365` receives immediate Critical escalation ahead of a minor shortage on a slow-moving **Class C** accessory.