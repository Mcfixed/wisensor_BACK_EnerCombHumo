# app/schemas/meter.py
from pydantic import BaseModel
from typing import Optional

class MeterBase(BaseModel):
    name: str
    capacity: int
    fuel_type: str
    sensor_key: str # Ej: "sensor_0"
    device_id: int

class MeterCreate(MeterBase):
    pass

class MeterUpdate(BaseModel):
    name: Optional[str] = None
    capacity: Optional[int] = None
    fuel_type: Optional[str] = None
    sensor_key: Optional[str] = None
    device_id: Optional[int] = None # Permitir moverlo de device

class Meter(MeterBase):
    id: int
    
    class Config:
        from_attributes = True