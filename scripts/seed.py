"""Seed PostgreSQL with clean DataCo history + synthetic procurement & inventory data.

Safe to run multiple times (idempotent via PostgreSQL ON CONFLICT DO NOTHING).
"""

import random
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

# Allow running directly as: python scripts/seed.py
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.core.database import SessionLocal
from app.models import (
    Inventory,
    POItem,
    Product,
    PurchaseOrder,
    Sale,
    Supplier,
    SupplierProduct,
    Warehouse,
)

SEED = 42
AS_OF_DATE = date(2017, 8, 31)  # End of train_history.csv
HISTORY_CSV = ROOT_DIR / "data" / "processed" / "train_history.csv"
BATCH_SIZE = 2000

SUPPLIER_PROFILES = [
    {"name": "Nordic Supply Co", "country": "Germany", "rating": "4.70", "terms": "Net 30", "profile": "reliable"},
    {"name": "Pacific Rim Goods", "country": "Japan", "rating": "4.60", "terms": "Net 45", "profile": "reliable"},
    {"name": "Heartland Direct", "country": "USA", "rating": "4.50", "terms": "Net 30", "profile": "reliable"},
    {"name": "Bharat Precision Ltd", "country": "India", "rating": "4.20", "terms": "Net 30", "profile": "mixed"},
    {"name": "Andes Trade Group", "country": "Mexico", "rating": "4.10", "terms": "Net 45", "profile": "mixed"},
    {"name": "Vistula Imports", "country": "Poland", "rating": "4.30", "terms": "Net 30", "profile": "reliable"},
    # Deliberately risky suppliers for analytics & AI recommendations:
    {"name": "Apex Global Freight", "country": "China", "rating": "2.70", "terms": "Net 15", "profile": "late"},
    {"name": "BudgetSource Mfg", "country": "Vietnam", "rating": "2.90", "terms": "Net 15", "profile": "defective"},
]


def to_money(value: float) -> Decimal:
    return Decimal(f"{round(float(value), 2):.2f}")


def main() -> None:
    random.seed(SEED)
    np.random.seed(SEED)
    fake = Faker()
    Faker.seed(SEED)

    if not HISTORY_CSV.exists():
        raise FileNotFoundError(
            f"{HISTORY_CSV} not found. Run: python scripts/prepare_dataco.py"
        )

    print(f"Loading {HISTORY_CSV} ...")
    df = pd.read_csv(HISTORY_CSV)
    df["order_timestamp"] = pd.to_datetime(df["order_timestamp"], utc=True)
    df["order_date"] = pd.to_datetime(df["order_date"]).dt.date
    print(f"Loaded {len(df):,} history rows.")

    with SessionLocal() as db:
        # ------------------------------------------------------------------
        # 1. Warehouses (5 DataCo Markets)
        # ------------------------------------------------------------------
        markets = sorted(df["market"].unique())
        wh_rows = [
            {"code": m.upper().replace(" ", "_"), "name": str(m)}
            for m in markets
        ]
        db.execute(
            pg_insert(Warehouse)
            .values(wh_rows)
            .on_conflict_do_nothing(index_elements=["code"])
        )
        db.commit()
        wh_map = {w.name: w.id for w in db.scalars(select(Warehouse)).all()}
        wh_code_map = {w.code: w.id for w in db.scalars(select(Warehouse)).all()}
        print(f"Warehouses ready: {len(wh_map)}")

        # ------------------------------------------------------------------
        # 2. Products (87 active SKUs from clean window)
        # ------------------------------------------------------------------
        prod_df = (
            df.groupby("product_card_id", as_index=False)
            .agg(
                name=("product_name", "first"),
                category=("category", "first"),
                department=("department", "first"),
                unit_price=("unit_price", "median"),
            )
            .sort_values("product_card_id")
        )
        prod_rows = []
        for row in prod_df.itertuples(index=False):
            price = max(float(row.unit_price), 1.0)
            cost = max(price * 0.65, 0.5)       # 35% baseline gross margin
            holding = max(cost * 0.22, 0.1)     # 22% annual holding cost rule of thumb
            prod_rows.append(
                {
                    "sku": f"SKU-{int(row.product_card_id)}",
                    "name": str(row.name),
                    "category": str(row.category),
                    "department": str(row.department),
                    "unit_price": to_money(price),
                    "unit_cost": to_money(cost),
                    "holding_cost_per_unit": to_money(holding),
                    "shelf_life_days": None,
                    "is_active": True,
                }
            )
        db.execute(
            pg_insert(Product)
            .values(prod_rows)
            .on_conflict_do_nothing(index_elements=["sku"])
        )
        db.commit()

        products = db.scalars(select(Product).order_by(Product.sku)).all()
        prod_map = {int(p.sku.replace("SKU-", "")): p.id for p in products}
        prod_by_sku = {p.sku: p for p in products}
        print(f"Products ready: {len(products)}")

        # ------------------------------------------------------------------
        # 3. Sales (batched idempotent insert — skips existing order items)
        # ------------------------------------------------------------------
        existing_sales = db.scalar(select(func.count(Sale.id))) or 0
        if existing_sales < len(df):
            print(f"Inserting {len(df):,} sales rows in batches of {BATCH_SIZE:,} ...")
            records = []
            for r in df.itertuples(index=False):
                records.append(
                    {
                        "external_order_id": int(r.external_order_id),
                        "external_order_item_id": int(r.external_order_item_id),
                        "order_date": r.order_date,
                        "order_timestamp": r.order_timestamp.to_pydatetime(),
                        "product_id": prod_map[int(r.product_card_id)],
                        "warehouse_id": wh_map[str(r.market)],
                        "qty": int(r.qty),
                        "revenue": to_money(r.revenue),
                        "discount": to_money(r.discount),
                        "profit": to_money(r.profit),
                        "shipping_mode": str(r.shipping_mode),
                        "scheduled_shipping_days": int(r.scheduled_shipping_days),
                        "actual_shipping_days": int(r.actual_shipping_days),
                        "late_delivery_risk": bool(r.late_delivery_risk),
                        "order_status": str(r.order_status),
                        "delivery_status": str(r.delivery_status),
                    }
                )
                if len(records) >= BATCH_SIZE:
                    db.execute(
                        pg_insert(Sale)
                        .values(records)
                        .on_conflict_do_nothing(index_elements=["external_order_item_id"])
                    )
                    db.commit()
                    records.clear()

            if records:
                db.execute(
                    pg_insert(Sale)
                    .values(records)
                    .on_conflict_do_nothing(index_elements=["external_order_item_id"])
                )
                db.commit()
            print("Sales insert complete.")
        else:
            print(f"Sales already seeded ({existing_sales:,} rows) — skipping.")

        # ------------------------------------------------------------------
        # 4. Suppliers (6 reliable/mixed + 2 deliberately risky)
        # ------------------------------------------------------------------
        sup_rows = [
            {
                "name": s["name"],
                "country": s["country"],
                "rating": Decimal(s["rating"]),
                "payment_terms": s["terms"],
                "is_active": True,
            }
            for s in SUPPLIER_PROFILES
        ]
        db.execute(
            pg_insert(Supplier)
            .values(sup_rows)
            .on_conflict_do_nothing(index_elements=["name"])
        )
        db.commit()
        suppliers = db.scalars(select(Supplier)).all()
        profile_by_id = {
            s.id: next(p["profile"] for p in SUPPLIER_PROFILES if p["name"] == s.name)
            for s in suppliers
        }
        print(f"Suppliers ready: {len(suppliers)}")

        # ------------------------------------------------------------------
        # 5. Supplier-Product Contracts (5 SKUs intentionally single-sourced)
        # ------------------------------------------------------------------
        sp_rows = []
        single_source_skus = {p.sku for p in products[10:15]}
        for p in products:
            if p.sku in single_source_skus:
                chosen = random.sample(suppliers, 1)
            else:
                chosen = random.sample(suppliers, random.choice([2, 3]))

            # Make Apex Global Freight primary on SKU-365 so switching suppliers is realistic!
            if p.sku == "SKU-365":
                apex = next(s for s in suppliers if s.name == "Apex Global Freight")
                nordic = next(s for s in suppliers if s.name == "Nordic Supply Co")
                chosen = [apex, nordic]

            for idx, sup in enumerate(chosen):
                prof = profile_by_id[sup.id]
                price_mult = 0.92 if prof == "defective" else random.uniform(0.95, 1.10)
                lead = random.randint(10, 18) if prof == "late" else random.randint(4, 11)
                sp_rows.append(
                    {
                        "supplier_id": sup.id,
                        "product_id": p.id,
                        "unit_price": to_money(float(p.unit_cost) * price_mult),
                        "moq": random.choice([10, 20, 25, 50]),
                        "lead_time_days": lead,
                        "is_primary": idx == 0,
                    }
                )
        db.execute(
            pg_insert(SupplierProduct)
            .values(sp_rows)
            .on_conflict_do_nothing(index_elements=["supplier_id", "product_id"])
        )
        db.commit()
        print(f"Supplier-Product links ready: {len(sp_rows)}")

        # ------------------------------------------------------------------
        # 6. Purchase Orders & PO Items (120 POs anchored to 2017-08-31)
        # ------------------------------------------------------------------
        existing_pos = db.scalar(select(func.count(PurchaseOrder.id))) or 0
        if existing_pos == 0:
            sp_all = db.scalars(select(SupplierProduct)).all()
            sp_by_sup: dict[int, list[SupplierProduct]] = {}
            for sp in sp_all:
                sp_by_sup.setdefault(sp.supplier_id, []).append(sp)

            wh_ids = list(wh_map.values())
            for i in range(1, 121):
                sup = random.choice(suppliers)
                prof = profile_by_id[sup.id]
                catalog = sp_by_sup.get(sup.id, [])
                if not catalog:
                    continue

                ordered_dt = AS_OF_DATE - timedelta(days=random.randint(5, 360))
                line_contracts = random.sample(catalog, min(len(catalog), random.randint(1, 3)))
                max_lead = max(c.lead_time_days for c in line_contracts)
                expected_dt = ordered_dt + timedelta(days=max_lead)

                if expected_dt > AS_OF_DATE - timedelta(days=3) and random.random() < 0.7:
                    status = "ordered"
                    received_dt = None
                else:
                    if prof == "late":
                        delay = random.randint(4, 10) if random.random() < 0.75 else random.randint(-1, 1)
                    elif prof == "mixed":
                        delay = random.randint(2, 5) if random.random() < 0.35 else random.randint(-2, 0)
                    else:
                        delay = random.randint(1, 3) if random.random() < 0.12 else random.randint(-2, 0)
                    received_dt = expected_dt + timedelta(days=delay)
                    status = "late" if received_dt > expected_dt else "received"

                items = []
                total_cost = Decimal("0.00")
                for c in line_contracts:
                    qty_ord = int(c.moq * random.randint(1, 4))
                    if received_dt is None:
                        qty_rec, defects = 0, 0
                    else:
                        qty_rec = qty_ord
                        if prof == "defective":
                            defects = max(1, int(qty_rec * random.uniform(0.12, 0.18)))
                        elif prof == "mixed":
                            defects = int(qty_rec * random.uniform(0.01, 0.04))
                        else:
                            defects = int(qty_rec * random.uniform(0.0, 0.02))
                    line_cost = c.unit_price * qty_ord
                    total_cost += line_cost
                    items.append(
                        POItem(
                            product_id=c.product_id,
                            qty_ordered=qty_ord,
                            qty_received=qty_rec,
                            defect_qty=defects,
                            unit_price=c.unit_price,
                        )
                    )

                po = PurchaseOrder(
                    po_number=f"PO-2017-{i:04d}",
                    supplier_id=sup.id,
                    warehouse_id=random.choice(wh_ids),
                    status=status,
                    ordered_date=ordered_dt,
                    expected_date=expected_dt,
                    received_date=received_dt,
                    total_cost=to_money(float(total_cost)),
                    items=items,
                )
                db.add(po)
            db.commit()
            print("Purchase orders seeded: 120")
        else:
            print(f"Purchase orders already seeded ({existing_pos}) — skipping.")

        # ------------------------------------------------------------------
        # 7. Inventory (scaled from real last-90-day demand + injected risks!)
        # ------------------------------------------------------------------
        cutoff = AS_OF_DATE - timedelta(days=90)
        recent_sales = (
            db.execute(
                select(
                    Sale.product_id,
                    Sale.warehouse_id,
                    func.sum(Sale.qty).label("total_qty"),
                )
                .where(Sale.order_date >= cutoff)
                .group_by(Sale.product_id, Sale.warehouse_id)
            ).all()
        )
        avg_daily_map = {
            (row.product_id, row.warehouse_id): float(row.total_qty) / 90.0
            for row in recent_sales
        }

        overstock_targets = {
            ("SKU-1004", "USCA"),
            ("SKU-1073", "PACIFIC_ASIA"),
            ("SKU-957", "USCA"),
            ("SKU-403", "EUROPE"),
        }

        inv_rows = []
        for p in products:
            for wh_code, wh_id in wh_code_map.items():
                avg_d = avg_daily_map.get((p.id, wh_id), 0.2)
                if p.sku == "SKU-365" and wh_code == "EUROPE":
                    qty_on_hand = max(2, int(avg_d * 2))       # Injected imminent stockout (~2 days!)
                elif p.sku == "SKU-502" and wh_code == "LATAM":
                    qty_on_hand = max(4, int(avg_d * 4))       # Injected severe shortage (~4 days!)
                elif (p.sku, wh_code) in overstock_targets:
                    qty_on_hand = max(120, int(avg_d * 150))   # Injected excess stock (~150 days!)
                else:
                    qty_on_hand = max(10, int(avg_d * random.randint(20, 45)))

                qty_reserved = int(qty_on_hand * random.uniform(0.0, 0.12))
                inv_rows.append(
                    {
                        "product_id": p.id,
                        "warehouse_id": wh_id,
                        "qty_on_hand": qty_on_hand,
                        "qty_reserved": qty_reserved,
                        "reorder_target_days": 30,
                    }
                )
        db.execute(
            pg_insert(Inventory)
            .values(inv_rows)
            .on_conflict_do_nothing(index_elements=["product_id", "warehouse_id"])
        )
        db.commit()

        # ------------------------------------------------------------------
        # 8. Final Row-Count Summary
        # ------------------------------------------------------------------
        print("\n=== PostgreSQL Table Counts ===")
        for label, model in [
            ("warehouses", Warehouse),
            ("products", Product),
            ("sales", Sale),
            ("suppliers", Supplier),
            ("supplier_products", SupplierProduct),
            ("purchase_orders", PurchaseOrder),
            ("po_items", POItem),
            ("inventory", Inventory),
        ]:
            count = db.scalar(select(func.count()).select_from(model))
            print(f"  {label:<20} {count:>8,}")


if __name__ == "__main__":
    main()