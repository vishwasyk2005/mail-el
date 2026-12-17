from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, model_validator

from backend.services.vessel_profiles import get_profile

class PassageRequest(BaseModel):
    origin_id: str
    destination_id: str
    safety_buffer_km: float = Field(default=1.0, ge=0, le=10)
    planned_at: datetime | None = None


class VesselComparisonRequest(PassageRequest, extra='forbid'):
    speed_knots: Literal[12] = 12


class RouteRequest(PassageRequest):
    vessel_profile_id: str | None = Field(default=None, max_length=64)
    speed_knots: float = Field(default=12, ge=4, le=28)
    reference_fuel_tpd: float = Field(default=24, gt=0, le=500)
    departure_window_hours: Literal[0, 6, 12, 24, 48, 72, 96] = 0
    waiting_fuel_tpd: float | None = Field(default=None, ge=0, le=500)

    @model_validator(mode='after')
    def apply_vessel_rate(self):
        profile = get_profile(self.vessel_profile_id, self.speed_knots)
        if profile:
            if 'reference_fuel_tpd' in self.model_fields_set and self.reference_fuel_tpd != profile.reference_tpd:
                raise ValueError('Choose a vessel profile or a custom fuel rate. The two rates conflict.')
            self.reference_fuel_tpd = profile.reference_tpd
        return self

class CommandRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1500)
