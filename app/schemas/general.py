# app/schemas/general.py
from pydantic import BaseModel, Field
from typing import List, Optional, Literal
from enum import Enum

# --- Tipos Comunes ---
class SensorType(str, Enum):
    combustible = "combustible"
    energia = "energia"

class CenterStatus(str, Enum):
    secure = "secure"
    warning = "warning"
    danger = "danger"
    neutral = "neutral"

# --- Sensor Genérico para el Mapa (Popup) ---
class MapViewSensor(BaseModel):
    id: str = Field(..., description="ID único del sensor (dev_eui-key o dev_eui)")
    name: str
    type: SensorType
    # Parámetros Clave (Mostrar el nivel/consumo en el popup)
    primaryValue: float = Field(..., description="Nivel actual (Litros) o Consumo Diario (kWh)")
    primaryUnit: Literal["L", "kWh"]
    status: CenterStatus
    detailId: str = Field(..., description="ID para navegar al detalle (center_id o dev_eui)")

# --- Centro Unificado para el Mapa ---
class MapViewUnifiedCenter(BaseModel):
    id: str
    name: str
    location: str
    lat: Optional[float]
    lng: Optional[float]
    sensors: List[MapViewSensor]
    totalStatus: CenterStatus = Field(..., description="Peor estado de todos los sensores del centro")
    
class EnergyHistoryPoint(BaseModel):
    time: str
    value: float

class CenterEnergyHistoryResponse(BaseModel):
    # Aquí consolidaremos el consumo agregado de todos los dispositivos del centro
    consumptionHistory: List[EnergyHistoryPoint]

#nuevo
class HistoryPoint(BaseModel):
    time: str
    value: float

# Modelo para una serie de datos (una línea en el gráfico)
class HistorySeries(BaseModel):
    name: str             # Nombre del dispositivo (ej: "Medidor General")
    data: List[HistoryPoint]

# Modelo de respuesta final (contiene múltiples series)
class CenterEnergyHistoryResponse(BaseModel):
    consumptionHistory: List[HistorySeries]