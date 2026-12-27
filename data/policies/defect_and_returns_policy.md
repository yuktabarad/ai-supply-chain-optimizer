# Supplier Defect, Quality & Returns Policy

**Policy ID:** POL-QLT-010  
**Effective Date:** January 2026  
**Owner:** Quality Assurance & Sourcing  

## 1. Purpose
Defective inventory carries double cost: lost purchase capital plus emergency replacement delays and customer returns. This policy defines acceptable defect limits, incoming quality inspections, and supplier remedies tied to `po_items.defect_qty`.

## 2. Quality Performance Tiers
- **Acceptable (≤ 3.0% defect rate):** Standard receiving workflow; random spot-check inspection (5% of cartons).
- **Warning (3.1% to 9.9% defect rate):** Triggers **Medium Risk** status, formal supplier quality notice, and 25% incoming lot inspection on the next two POs.
- **Critical (≥ 10.0% defect rate):** Triggers **High Risk** single-factor override regardless of on-time delivery score. Suspends automatic primary reordering and mandates **100% incoming inspection** on any open shipments.

## 3. Financial Recovery & Remediation
- For any received PO line with a defect rate above **3.0%**, Procurement must request a **credit memo, refund, or free replacement batch** within 5 business days of receiving inspection.
- Quarantine defective units immediately—do **not** add defective units into usable `qty_on_hand` inventory.
- A supplier may exit **Critical** status only after delivering **3 consecutive completed POs** at ≤ 3.0% defect rate.

## 4. Total Landed Cost Principle
A cheap unit price does **not** win sourcing decisions when defects are high. Analysts must compare **effective cost per good unit**:
`effective_unit_cost = quoted_unit_price ÷ (1 - defect_rate)`

## 5. Worked Example
`BudgetSource Mfg` offers an 8% lower unit price than competitors, **but** carries a **14.64% defect rate**. Its effective cost per usable unit is `0.92 ÷ (1 - 0.1464) = 1.08×` baseline—meaning it is actually **more expensive** than reliable suppliers, even before counting return handling and customer delays!