# app/api/routers/meter.py
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from app.db.database import get_db
from app.crud import crud_meter, crud_device
from app.schemas import meter as meter_schema

router = APIRouter()

@router.post("/meters", response_model=meter_schema.Meter, status_code=status.HTTP_201_CREATED)
def create_new_meter(
    meter: meter_schema.MeterCreate,
    db: Session = Depends(get_db)
):
    """
    Crea un nuevo medidor (tanque) y lo asocia a un device.
    El device debe existir y ser de tipo 'combustible'.
    """
    # La lógica de validación está en crud_meter.create_meter
    return crud_meter.create_meter(db=db, meter=meter)

@router.get("/devices/{device_id}/meters", response_model=List[meter_schema.Meter])
def read_meters_for_device(
    device_id: int,
    db: Session = Depends(get_db)
):
    """
    Obtiene todos los medidores (tanques) configurados para un device específico.
    """
    db_device = crud_device.get_device(db, device_id=device_id)
    if not db_device:
        raise HTTPException(status_code=404, detail="Device no encontrado")
        
    return crud_meter.get_meters_by_device(db=db, device_id=device_id)

@router.patch("/meters/{meter_id}", response_model=meter_schema.Meter)
def update_existing_meter(
    meter_id: int,
    meter_in: meter_schema.MeterUpdate,
    db: Session = Depends(get_db)
):
    """
    Actualiza la configuración de un medidor (nombre, capacidad, etc.)
    """
    db_meter = crud_meter.update_meter(db=db, meter_id=meter_id, meter_in=meter_in)
    if db_meter is None:
        raise HTTPException(status_code=404, detail="Medidor no encontrado")
    return db_meter

@router.delete("/meters/{meter_id}", response_model=meter_schema.Meter)
def delete_existing_meter(
    meter_id: int,
    db: Session = Depends(get_db)
):
    """
    Elimina un medidor.
    """
    db_meter = crud_meter.delete_meter(db=db, meter_id=meter_id)
    if db_meter is None:
        raise HTTPException(status_code=404, detail="Medidor no encontrado")
    return db_meter