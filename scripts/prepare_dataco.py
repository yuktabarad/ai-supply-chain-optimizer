"""Clean raw DataCo CSV and split it into history + Sept 2017 replay holdout.

Rules applied (discovered in notebooks/01_eda.ipynb):
1. Read with latin1 encoding.
2. Exclude CANCELED and SUSPECTED_FRAUD orders from real sales demand.
3. Keep the clean window 2015-01-01 to 2017-09-30 (excludes Oct 2017 catalog cliff).
4. Drop unused / PII columns (names, emails, passwords, empty Product Description, etc.).
5. Split in time:
   - 2015-01-01 .. 2017-08-31 -> train_history.csv (initial DB seed)
   - 2017-09-01 .. 2017-09-30 -> replay_sept_2017.csv (simulated future incoming orders)
"""

from pathlib import Path
import pandas as pd

RAW_PATH = Path("data/raw/DataCoSupplyChainDataset.csv")
OUT_DIR = Path("data/processed")

KEEP_COLUMNS = {
    "Order Id": "external_order_id",
    "Order Item Id": "external_order_item_id",
    "order date (DateOrders)": "order_timestamp",
    "Order Status": "order_status",
    "Delivery Status": "delivery_status",
    "Market": "market",
    "Product Card Id": "product_card_id",
    "Product Name": "product_name",
    "Category Name": "category",
    "Department Name": "department",
    "Order Item Product Price": "unit_price",
    "Order Item Quantity": "qty",
    "Order Item Total": "revenue",
    "Order Item Discount": "discount",
    "Order Profit Per Order": "profit",
    "Shipping Mode": "shipping_mode",
    "Days for shipment (scheduled)": "scheduled_shipping_days",
    "Days for shipping (real)": "actual_shipping_days",
    "Late_delivery_risk": "late_delivery_risk",
}


def main() -> None:
    if not RAW_PATH.exists():
        raise FileNotFoundError(f"Missing raw dataset: {RAW_PATH}")

    print(f"Reading {RAW_PATH} ...")
    df = pd.read_csv(RAW_PATH, encoding="latin1", usecols=list(KEEP_COLUMNS.keys()))
    df = df.rename(columns=KEEP_COLUMNS)
    print(f"Raw rows: {len(df):,}")

    # 1. Remove canceled & suspected fraud orders
    df = df[~df["order_status"].isin(["CANCELED", "SUSPECTED_FRAUD"])].copy()
    print(f"After dropping canceled/fraud: {len(df):,}")

    # 2. Parse timestamp and create pure date column
    df["order_timestamp"] = pd.to_datetime(df["order_timestamp"])
    df["order_date"] = df["order_timestamp"].dt.date

    # 3. Filter clean demand window (2015-01-01 through 2017-09-30)
    mask_clean = (df["order_timestamp"] >= "2015-01-01") & (
        df["order_timestamp"] <= "2017-09-30 23:59:59"
    )
    df = df[mask_clean].copy()
    print(f"After clean window (2015-01 to 2017-09): {len(df):,}")

    # 4. Clean types
    df["late_delivery_risk"] = df["late_delivery_risk"].astype(bool)
    df["qty"] = df["qty"].astype(int)
    df = df.drop_duplicates(subset=["external_order_item_id"])
    df = df.sort_values("order_timestamp").reset_index(drop=True)

    # 5. Time-based split for honest incremental replay
    history_df = df[df["order_timestamp"] < "2017-09-01"].copy()
    replay_df = df[df["order_timestamp"] >= "2017-09-01"].copy()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    history_path = OUT_DIR / "train_history.csv"
    replay_path = OUT_DIR / "replay_sept_2017.csv"

    history_df.to_csv(history_path, index=False)
    replay_df.to_csv(replay_path, index=False)

    print(f"\nSaved {history_path}: {len(history_df):,} rows ({history_df['order_date'].min()} -> {history_df['order_date'].max()})")
    print(f"Saved {replay_path}: {len(replay_df):,} rows ({replay_df['order_date'].min()} -> {replay_df['order_date'].max()})")
    print(f"Unique products in history: {history_df['product_card_id'].nunique()}")
    print(f"Unique markets in history: {history_df['market'].nunique()}")


if __name__ == "__main__":
    main()