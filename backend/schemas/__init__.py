from datetime import datetime
from pydantic import BaseModel, Field

class RouteRequest(BaseModel):
    origin_id: str
    destination_id: str
    speed_knots: float = Field(default=12, ge=4, le=28)
    reference_fuel_tpd: float = Field(default=24, gt=0, le=500)
    safety_buffer_km: float = Field(default=1.0, ge=0, le=10)
    planned_at: datetime | None = None

class CommandRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1500)
