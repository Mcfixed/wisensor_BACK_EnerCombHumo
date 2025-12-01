# app/schemas/fuel.py
from pydantic import BaseModel, Field
from typing import List, Optional
import datetime
from enum import Enum
# --- Schema de Ayuda (Se mantiene) ---
# Parsea los sub-objetos "sensor_0", "sensor_1", etc.
class MongoSensorReading(BaseModel):
    volume_L: float | None = 0.0
    percentage: float | None = 0.0
    pressure_Bar: float | None = 0.0

    class Config:
        extra = 'ignore'

# --- Schemas de Ayuda (Se mantienen) ---
class MongoLocation(BaseModel):
    latitude: float = 0.0
    longitude: float = 0.0
    class Config:
        extra = 'ignore'

class MongoRxInfo(BaseModel):
    location: Optional[MongoLocation] = None
    class Config:
        extra = 'ignore'

# --- (MongoFuelObject y MongoFuelDoc ELIMINADOS) ---
# Ya no son necesarios, parsearemos el dict de Mongo manualmente.


# --- Schemas de Salida (Se mantienen sin cambios) ---
class FuelSensorData(BaseModel):
    """ Coincide con la 'interface SensorData' de React """
    volume_L: float
    percentage: float
    pressure_Bar: float
    sensor_ok: bool
    lastUpdate: str
    latitude: float
    longitude: float

class FuelTank(BaseModel):
    """ Coincide con la 'interface Tank' de React """
    id: str 
    name: str
    capacity: int
    fuelType: str
    sensor: FuelSensorData
    centerId: str 

class FuelCenter(BaseModel):
    """ Coincide con la 'interface Center' de React """
    id: str
    name: str
    location: str # Este string lo poblaremos desde lat/lon
    status: str
    tanks: List[FuelTank]
    totalCapacity: int
    currentInventory: float

    class Config:
        from_attributes = True
        
class TankStatus(str, Enum):
    """ El estado se calcula por tanque para la nueva vista """
    normal = "normal"
    warning = "warning"
    critical = "critical"

class MapViewTank(BaseModel):
    """
    Coincide con la interface 'Tank' de GeneralC.tsx
    """
    id: str
    name: str
    currentLevel: float  # (viene de volume_L)
    capacity: int
    fuelType: str
    status: TankStatus   # (calculado en el backend)
    lastUpdate: str

class MapViewCenter(BaseModel):
    """
    Coincide con la interface 'Center' de GeneralC.tsx
    """
    id: str
    name: str
    location: str      # (String de ubicación, ej: "Puerto Montt")
    lat: float | None  # (Coordenada real de SQL)
    lng: float | None  # (Coordenada real de SQL)
    tanks: List[MapViewTank]

    class Config:
        from_attributes = True
class HistoryPoint(BaseModel):
    time: str
    value: float

class TankHistory(BaseModel):
    tankId: str
    tankName: str
    fuelType: str
    data: List[HistoryPoint]

class CenterHistoryResponse(BaseModel):
    volumeHistory: List[TankHistory]     # Series de tiempo de Litros por tanque
    pressureHistory: List[TankHistory]   # Series de tiempo de Presión por tanque
    percentageHistory: List[TankHistory] # Series de tiempo de Porcentaje por tanque        