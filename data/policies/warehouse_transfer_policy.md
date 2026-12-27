# Inter-Warehouse Transfer Policy

**Policy ID:** POL-LOG-006  
**Effective Date:** January 2026  
**Owner:** Regional Logistics Operations  

## 1. Purpose
Operating five regional warehouses (`EUROPE`, `PACIFIC_ASIA`, `USCA`, `AFRICA`, `LATAM`) allows the business to rebalance inventory internally instead of placing costly emergency supplier orders while another hub sits overstocked.

## 2. Eligibility Rules
- **Receiving Warehouse (Recipient):** Must have **fewer than 14 days of cover** or sit below its Reorder Point (ROP). Priority goes to **Critical (< 5 days)** Class A shortages.
- **Sending Warehouse (Donor):** Must hold **more than 60 days of cover** *before* transfer, and must retain **at least 30 days of cover** (and stay above its ROP) *after* the transfer leaves.

## 3. Transfer Quantity & Cost Comparison
- Never transfer fewer than **10 units** unless the receiving SKU is a high-value item (> $200 unit cost).
- Compare **internal transfer freight cost** against **expedited external supplier freight + lead time**:
  - Choose **transfer** when transit time is faster than supplier delivery AND transfer cost is lower than expedited purchase premium.
  - Choose **external reorder** when donor stock is unavailable or transfer transit exceeds days remaining until stockout.

## 4. Execution & Approval
- Internal transfers valued under **$5,000** require Warehouse Lead approval at both donor and recipient hubs.
- Transfers valued at **$5,000 or more** require **Supply Chain Manager** sign-off.
- Update `qty_reserved` immediately at the donor warehouse upon approval to prevent double-allocating the same units.

## 5. Worked Example
If `SKU-502` in `LATAM` has **3.8 days of cover** and `USCA` holds **110 days of cover**, transferring 35 days of `LATAM`'s demand from `USCA` resolves the imminent stockout and trims `USCA`'s excess stock simultaneously—without spending new procurement capital.