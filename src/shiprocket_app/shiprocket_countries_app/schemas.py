from typing import List, Optional
from pydantic import BaseModel, Field


class Country(BaseModel):
    id: Optional[int] = Field(None, description="Use as country_id for zones (India = 99)")
    name: Optional[str] = None
    iso_code_2: Optional[str] = None
    iso_code_3: Optional[str] = None
    isd_code: Optional[str] = None
    postcode_required: Optional[bool] = None


class CountryListResponse(BaseModel):
    total: int
    countries: List[Country]


class Zone(BaseModel):
    id: Optional[int] = None
    code: Optional[str] = None
    state_code: Optional[str] = None
    name: Optional[str] = None


class ZoneListResponse(BaseModel):
    country_id: int
    total: int
    zones: List[Zone]


class PostcodeDetails(BaseModel):
    postcode: str
    city: Optional[str] = None
    state: Optional[str] = None
    state_code: Optional[str] = None
    country: Optional[str] = None
    localities: List[str] = []
    latitude: Optional[str] = None
    longitude: Optional[str] = None
