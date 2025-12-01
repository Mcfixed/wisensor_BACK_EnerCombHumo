# app/models/medidor.py
from sqlalchemy import Column, Integer, String, ForeignKey, Float
from sqlalchemy.orm import relationship
from app.db.database import Base

class Meter(Base):
    __tablename__ = "medidores"

    id = Column(Integer, primary_key=True, index=True)
    
    # --- Configuración del Tanque ---
    name = Column(String, nullable=False, default="Nuevo Tanque")
    capacity = Column(Integer, nullable=False, default=10000)
    fuel_type = Column(String, nullable=False, default="Diesel")
    
    sensor_key = Column(String, nullable=False, index=True) 

    # --- Relación con el Device ---
    device_id = Column(Integer, ForeignKey("devices.id"))
    device = relationship("Device", back_populates="medidores")