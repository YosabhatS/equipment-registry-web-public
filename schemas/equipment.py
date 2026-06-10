from decimal import Decimal
from pydantic import BaseModel, Field


class EquipmentBase(BaseModel):
    registration_no: str            = Field(min_length=1, max_length=100)
    name: str                       = Field(min_length=1, max_length=500)
    description: str | None         = Field(None, max_length=2000)
    brand: str | None               = Field(None, max_length=200)
    model: str | None               = Field(None, max_length=200)
    country_of_origin: str | None   = Field(None, max_length=100)
    quantity: int                   = Field(1, ge=1)
    unit: str | None                = Field(None, max_length=50)
    unit_price: Decimal | None      = Field(None, ge=0)
    fiscal_year: int | None         = Field(None, ge=2400, le=2700)
    acquisition_method_id: int | None = None
    fund_type_id: int | None          = None
    status_id: int | None             = None
    building: str | None              = Field(None, max_length=500)


class EquipmentCreate(EquipmentBase):
    pass


class EquipmentUpdate(EquipmentBase):
    pass


class EquipmentRow(BaseModel):
    id: int
    registration_no: str
    name: str
    brand: str | None
    building: str | None
    quantity: int
    unit_price: Decimal | None
    fiscal_year: int | None
    status_name: str | None
    acquisition_method_name: str | None
    fund_type_name: str | None

    model_config = {"from_attributes": True}


class EquipmentDetail(EquipmentBase):
    id: int
    acquisition_method_name: str | None = None
    fund_type_name: str | None = None
    status_name: str | None = None

    model_config = {"from_attributes": True}


class SearchResult(BaseModel):
    rows: list[EquipmentRow]
    total: int
    total_pages: int
    page: int


class LocationHistoryItem(BaseModel):
    id: int
    location_id: int | None
    building: str | None
    user_id: int | None
    user_username: str | None
    moved_at: str
    note: str | None
