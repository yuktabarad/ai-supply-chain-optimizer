from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Warehouse(Base):
    """Regional fulfillment hubs mapped from DataCo's 5 Markets."""

    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    inventory_items: Mapped[list["Inventory"]] = relationship(back_populates="warehouse")
    sales: Mapped[list["Sale"]] = relationship(back_populates="warehouse")


class Product(Base):
    """Product catalog mapped from DataCo's 87 active SKUs (2015-01 to 2017-09 window)."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    sku: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Use Numeric (exact decimal) for money — never float (avoids rounding bugs)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    holding_cost_per_unit: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    shelf_life_days: Mapped[int | None] = mapped_column(Integer, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    inventory_items: Mapped[list["Inventory"]] = relationship(back_populates="product")
    sales: Mapped[list["Sale"]] = relationship(back_populates="product")


class Inventory(Base):
    """Current stock level for each (product, warehouse) pair."""

    __tablename__ = "inventory"
    __table_args__ = (
        # Guarantees one stock row per product per warehouse (no duplicate stock rows)
        UniqueConstraint("product_id", "warehouse_id", name="uq_inventory_product_warehouse"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    qty_on_hand: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    qty_reserved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reorder_target_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    product: Mapped["Product"] = relationship(back_populates="inventory_items")
    warehouse: Mapped["Warehouse"] = relationship(back_populates="inventory_items")


class Sale(Base):
    """Valid historical & live order line items (drives forecasting & delivery risk)."""

    __tablename__ = "sales"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    external_order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # UNIQUE constraint = safe incremental loading (never double-count an order line!)
    external_order_item_id: Mapped[int] = mapped_column(
        Integer, unique=True, nullable=False, index=True
    )

    order_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    order_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    revenue: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    profit: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)

    shipping_mode: Mapped[str] = mapped_column(String(50), nullable=False)
    scheduled_shipping_days: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_shipping_days: Mapped[int] = mapped_column(Integer, nullable=False)
    late_delivery_risk: Mapped[bool] = mapped_column(Boolean, nullable=False)
    order_status: Mapped[str] = mapped_column(String(50), nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(50), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    product: Mapped["Product"] = relationship(back_populates="sales")
    warehouse: Mapped["Warehouse"] = relationship(back_populates="sales")