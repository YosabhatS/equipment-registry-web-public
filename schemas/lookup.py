from pydantic import BaseModel


class LookupItem(BaseModel):
    id: int
    name: str


class LocationItem(BaseModel):
    id: int
    building: str | None


class LookupValues(BaseModel):
    acquisition_methods: list[LookupItem]
    fund_types: list[LookupItem]
    statuses: list[LookupItem]
    locations: list[LocationItem]
    fiscal_years: list[int]
