from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class SaleCreate(BaseModel):
    """Payload for incremental live sales ingestion via POST /sales."""

    external_order_id: int = Field(..., gt=0)
    external_order_item_id: int = Field(..., gt=0)
    order_date: date
    sku: str = Field(..., min_length=1, max_length=50)
    warehouse_code: str = Field(..., min_length=1, max_length=30)
    qty: int = Field(..., gt=0)
    revenue: Decimal = Field(..., ge=0)
    discount: Decimal = Field(default=Decimal("0.00"), ge=0)
    profit: Decimal = Field(default=Decimal("0.00"))
    shipping_mode: str = Field(default="Standard Class", max_length=50)
    scheduled_shipping_days: int = Field(default=4, ge=0)
    actual_shipping_days: int = Field(default=4, ge=0)
    late_delivery_risk: bool = False
    order_status: str = Field(default="COMPLETE", max_length=50)
    delivery_status: str = Field(default="Shipping on time", max_length=50)


class AlertStatusUpdate(BaseModel):
    status: Literal["open", "acknowledged", "resolved"]


class RecommendationDecision(BaseModel):
    status: Literal["approved", "rejected"]
    approved_by: str = Field(..., min_length=1, max_length=100)