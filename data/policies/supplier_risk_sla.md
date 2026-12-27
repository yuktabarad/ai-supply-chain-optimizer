# Supplier Risk & SLA Management Policy

**Policy ID:** POL-SUP-003  
**Effective Date:** January 2026  
**Owner:** Head of Strategic Sourcing  

## 1. Purpose
This policy establishes objective performance targets, risk scoring rules, and escalation procedures for all active suppliers. Poor supplier reliability directly causes stockouts, defect write-offs, and hidden emergency freight costs.

## 2. Service Level Agreement (SLA) Targets
- **On-Time Delivery (OTD):** Minimum **85%** of completed purchase orders received on or before `expected_date`.
- **Average Delivery Delay:** Maximum **1.0 day** average delay across completed POs.
- **Defect Rate:** Maximum **3.0%** defective units across total received quantity.
- **Dual-Sourcing Standard:** Every Class A and Class B SKU must maintain at least **two active approved suppliers** to prevent single-source disruption.

## 3. Risk Classification Rules (Score + Single-Factor Overrides)
Every supplier receives a composite **0–100 risk score** weighted across late rate (40 pts), average delay (20 pts), defect rate (25 pts), and single-source dependency (15 pts). Because a strong score in one area can mask a catastrophic failure in another, **single-factor overrides** apply:
- **High Risk:** Composite score **≥ 55**, **OR** late rate **≥ 60%** (on-time < 40%), **OR** defect rate **≥ 10%**.
- **Medium Risk:** Composite score **25–54**, **OR** late rate **30–59%**, **OR** defect rate **3.1–9.9%**.
- **Low Risk:** Below all thresholds above.

## 4. Mandatory Remediation Actions
- **High Risk Suppliers:** Shift **at least 70%** of new PO volume to an approved Low or Medium Risk backup supplier. Issue a formal Corrective Action Plan (CAP) requiring two consecutive clean quarters before restoring primary status.
- **Medium Risk Suppliers:** Place on monthly scorecard review and ensure backup supplier contracts are active.
- **Single-Sourced SKUs:** Open vendor onboarding within 60 days to qualify a secondary supplier.

## 5. Worked Example
`BudgetSource Mfg` achieves 94.4% on-time delivery, resulting in a composite score of only **27.9**. However, its defect rate is **14.64%**—well above the 10% single-factor override. Therefore, it **must** be classified as **High Risk**, paused from automatic primary reordering, and shifted to a qualified backup vendor.