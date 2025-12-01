from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Literal
from datetime import datetime

# --- Bloques básicos ---

class SmokeObject(BaseModel):
    """Datos técnicos del sensor"""
    pm1p0: float = 0.0
    pm2p5: float = 0.0
    pm4p0: float = 0.0
    pm10p0: float = 0.0
    vocIndex: float = 0.0
    noxIndex: float = 0.0
    temperature: float = 0.0
    humidity: float = 0.0
    alarmStatus: bool = False

# --- Schemas de Respuesta ---

class SmokeSensorSummary(BaseModel):
    """
    Para la vista de lista (Cards). 
    Muestra la última lectura disponible.
    """
    id: int # ID de Postgres
    devEui: str
    name: str
    centerName: str
    isOnline: bool # Calculado en base a la última fecha
    lastSeen: Optional[str]
    currentValues: Optional[SmokeObject] = None
    status: str = "neutral" 



class SmokeDeviceInfo(BaseModel):
    deviceName: str
    devEui: str
    centerName: str
    centerId: int

class SmokeHistoryPoint(BaseModel):
    time: str
    pm1p0: float # Nuevo
    pm2p5: float
    pm4p0: float # Nuevo
    pm10p0: float # Nuevo
    vocIndex: float
    temperature: float
    humidity: float

class SmokeAlert(BaseModel):
    id: str
    timestamp: str
    category: Literal['device', 'custom'] # Nuevo: Para filtrar en los tabs
    type: str
    message: str
    severity: str 

class SmokeDashboardResponse(BaseModel):
    deviceInfo: SmokeDeviceInfo
    currentValues: Optional[SmokeObject]
    history: List[SmokeHistoryPoint]
    alerts: List[SmokeAlert]    