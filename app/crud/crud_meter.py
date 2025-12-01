# app/crud/crud_meter.py
from sqlalchemy.orm import Session
from app.models.meter import Meter
from app.models.device import Device
from app.schemas import meter as meter_schema
from fastapi import HTTPException, status

def create_meter(db: Session, meter: meter_schema.MeterCreate) -> Meter:
    # 1. Verificar que el device existe
    db_device = db.query(Device).filter(Device.id == meter.device_id).first()
    if not db_device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail=f"Device con id={meter.device_id} no encontrado."
        )
        
    # 2. Verificar que el device sea de tipo combustible
    if db_device.type != "combustible":
         raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail=f"Device con id={meter.device_id} no es de tipo 'combustible'."
        )

    # 3. Crear el medidor
    db_meter = Meter(**meter.model_dump())
    db.add(db_meter)
    db.commit()
    db.refresh(db_meter)
    return db_meter

def get_meter(db: Session, meter_id: int) -> Meter | None:
    return db.query(Meter).filter(Meter.id == meter_id).first()

def get_meters_by_device(db: Session, device_id: int) -> list[Meter]:
    return db.query(Meter).filter(Meter.device_id == device_id).all()

def update_meter(db: Session, meter_id: int, meter_in: meter_schema.MeterUpdate) -> Meter | None:
    db_meter = get_meter(db, meter_id)
    if not db_meter:
        return None
    
    update_data = meter_in.model_dump(exclude_unset=True)
    
    # Si se cambia el device_id, verificar que el nuevo device exista
    if "device_id" in update_data:
        db_device = db.query(Device).filter(Device.id == update_data["device_id"]).first()
        if not db_device:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, 
                detail=f"Nuevo Device con id={update_data['device_id']} no encontrado."
            )

    for key, value in update_data.items():
        setattr(db_meter, key, value)
    
    db.add(db_meter)
    db.commit()
    db.refresh(db_meter)
    return db_meter

def delete_meter(db: Session, meter_id: int) -> Meter | None:
    db_meter = get_meter(db, meter_id)
    if db_meter:
        db.delete(db_meter)
        db.commit()
    return db_meter