import pytz
import pymongo
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from motor.motor_asyncio import AsyncIOMotorCollection

from app.db.database import get_db
from app.db.mongodb import get_mongo_smoke_collection
from app.api.dependencies import get_current_active_user
from app.models import user as user_model
from app.models import center as center_model
from app.models.association import UserCompany
from app.models.device import Device, DeviceType, DeviceStatus
from app.schemas.smoke import (
    SmokeSensorSummary, 
    SmokeDashboardResponse, 
    SmokeObject, 
    SmokeDeviceInfo, 
    SmokeHistoryPoint, 
    SmokeAlert
)

# Configuración de Zona Horaria
CHILE_TZ = pytz.timezone("America/Santiago")

router = APIRouter()

# --- Helpers ---

def _calculate_smoke_status(obj: dict, is_online: bool) -> str:
    """Calcula el estado (color) de la card basado en reglas de negocio."""
    if not is_online:
        return "neutral" # O 'danger' si prefieres alertar desconexión
    
    pm25 = obj.get("pm2p5", 0)
    voc = obj.get("vocIndex", 0)
    
    if pm25 > 150 or voc > 400:
        return "danger"
    if pm25 > 50 or voc > 200:
        return "warning"
    return "secure"

def _format_time_chile(utc_time) -> str:
    """Convierte UTC datetime a string ISO en hora Chile"""
    if utc_time is None: return None
    if utc_time.tzinfo is None:
        utc_time = utc_time.replace(tzinfo=timezone.utc)
    return utc_time.astimezone(CHILE_TZ).isoformat()

# -----------------------------------------------------------------------------
# 1. LISTA RESUMEN (Para la pantalla principal de Humo)
# -----------------------------------------------------------------------------
@router.get(
    "/summary",
    response_model=List[SmokeSensorSummary],
    summary="Obtiene todos los sensores de humo visibles por el usuario"
)
async def get_smoke_sensors_summary(
    db: Session = Depends(get_db),
    mongo_collection: AsyncIOMotorCollection = Depends(get_mongo_smoke_collection),
    current_user: user_model.User = Depends(get_current_active_user)
):
    # 1. Obtener empresas permitidas para el usuario
    user_company_links = db.query(UserCompany).filter(
        UserCompany.user_id == current_user.id
    ).all()
    if not user_company_links:
        return []
    allowed_company_ids = [link.company_id for link in user_company_links]

    # 2. Consultar Postgres: Dispositivos 'HUMO' en Centros de esas Empresas
    # Asumimos que DeviceType tiene un valor 'humo' o similar. Si es string literal, usa "humo"
    # Ajusta 'DeviceType.humo' según tu Enum real en app.models.device
    devices_pg = db.query(Device)\
        .join(center_model.Center)\
        .filter(
            center_model.Center.company_id.in_(allowed_company_ids),
            # IMPORTANTE: Filtramos por tipo de dispositivo
            Device.type == DeviceType.humo  # O "humo" si no está en el Enum aún
        ).all()

    summary_list = []

    # 3. Para cada dispositivo, buscar el ÚLTIMO dato en Mongo
    for dev in devices_pg:
        # Búsqueda optimizada: solo el último registro, proyección limitada
        latest_doc = await mongo_collection.find_one(
            {"deviceInfo.devEui": dev.dev_eui, "object": {"$type": "object"}},
            sort=[("time", pymongo.DESCENDING)],
            projection={"time": 1, "object": 1}
        )

        current_values = None
        is_online = False
        last_seen_str = None
        status = "neutral"

        if latest_doc:
            raw_time = latest_doc.get("time")
            last_seen_str = _format_time_chile(raw_time)
            
            # Verificar si está online (ej: dato en los últimos 20 mins)
            if raw_time:
                # Asegurar timezone aware para la resta
                now_utc = datetime.now(timezone.utc)
                if raw_time.tzinfo is None: raw_time = raw_time.replace(tzinfo=timezone.utc)
                
                if (now_utc - raw_time) < timedelta(minutes=20):
                    is_online = True

            obj_data = latest_doc.get("object", {})
            current_values = SmokeObject(**obj_data) # Validar con Pydantic
            
            status = _calculate_smoke_status(obj_data, is_online)

        summary_list.append(SmokeSensorSummary(
            id=dev.id,
            devEui=dev.dev_eui,
            name=dev.name,
            centerName=dev.center.name if dev.center else "Sin Centro",
            isOnline=is_online,
            lastSeen=last_seen_str,
            currentValues=current_values,
            status=status
        ))

    return summary_list


# -----------------------------------------------------------------------------
# 2. DETALLE DASHBOARD (Para la vista individual con gráficos)
# -----------------------------------------------------------------------------
@router.get(
    "/dashboard/{dev_eui}",
    response_model=SmokeDashboardResponse,
    summary="Obtiene historial multivariable y alertas clasificadas"
)
async def get_smoke_device_detail(
    dev_eui: str,
    time_range: str = Query("24h", description="Rango: 5m, 30m, 1h, 6h, 12h, 1d, 7d, 14d, 30d"),
    db: Session = Depends(get_db),
    mongo_collection: AsyncIOMotorCollection = Depends(get_mongo_smoke_collection),
    current_user: user_model.User = Depends(get_current_active_user)
):

    user_company_links = db.query(UserCompany).filter(UserCompany.user_id == current_user.id).all()
    allowed_company_ids = [link.company_id for link in user_company_links]

    device_pg = db.query(Device).join(center_model.Center).filter(
        Device.dev_eui == dev_eui,
        center_model.Center.company_id.in_(allowed_company_ids),
        Device.type == DeviceType.humo 
    ).first()

    if not device_pg:
        raise HTTPException(status_code=404, detail="Sensor no encontrado o sin acceso.")

    now_utc = datetime.now(timezone.utc)
    end_time = now_utc + timedelta(minutes=10) 
    
    USE_AGGREGATION = False
    num_buckets = 1000 

    if time_range == "5m": start_time = now_utc - timedelta(minutes=5)
    elif time_range == "30m": start_time = now_utc - timedelta(minutes=30)
    elif time_range == "1h": start_time = now_utc - timedelta(hours=1)
    elif time_range == "6h": start_time = now_utc - timedelta(hours=6)
    elif time_range == "12h": start_time = now_utc - timedelta(hours=12)
    elif time_range == "1d": start_time = now_utc - timedelta(days=1)

    elif time_range == "7d": 
        start_time = now_utc - timedelta(days=7)
        USE_AGGREGATION = True
    elif time_range == "14d": 
        start_time = now_utc - timedelta(days=14)
        USE_AGGREGATION = True
    elif time_range == "30d": 
        start_time = now_utc - timedelta(days=30)
        USE_AGGREGATION = True
    else: 
        start_time = now_utc - timedelta(hours=24)

    base_query = {
        "deviceInfo.devEui": dev_eui,
        "time": {"$gte": start_time, "$lte": end_time},
        "object": {"$type": "object"}
    }

    history_points = []
    
    if USE_AGGREGATION:
        pipeline = [
            {"$match": base_query},
            {"$bucketAuto": {
                "groupBy": "$time",
                "buckets": num_buckets,
                "output": {
                    "time": {"$first": "$time"},
                    "pm1p0": {"$avg": "$object.pm1p0"},
                    "pm2p5": {"$avg": "$object.pm2p5"},
                    "pm4p0": {"$avg": "$object.pm4p0"},
                    "pm10p0": {"$avg": "$object.pm10p0"},
                    "vocIndex": {"$avg": "$object.vocIndex"},
                    "temperature": {"$avg": "$object.temperature"},
                    "humidity": {"$avg": "$object.humidity"}
                }
            }},
            {"$sort": {"time": 1}}
        ]
        cursor = mongo_collection.aggregate(pipeline)
        chart_docs = await cursor.to_list(length=None)
    else:
        cursor = mongo_collection.find(
            base_query,
            projection={"time": 1, "object": 1}
        ).sort("time", pymongo.ASCENDING)
        chart_docs = await cursor.to_list(length=15000)
    for doc in chart_docs:
        if USE_AGGREGATION:
            obj = doc
            ts = doc["time"]
        else:
            obj = doc.get("object", {})
            ts = doc["time"]
        
        if ts.tzinfo is None: ts = ts.replace(tzinfo=timezone.utc)
        ts_str = ts.astimezone(CHILE_TZ).isoformat()

        history_points.append(SmokeHistoryPoint(
            time=ts_str,
            pm1p0=obj.get("pm1p0", 0),
            pm2p5=obj.get("pm2p5", 0),
            pm4p0=obj.get("pm4p0", 0),
            pm10p0=obj.get("pm10p0", 0),
            vocIndex=obj.get("vocIndex", 0),
            temperature=obj.get("temperature", 0),
            humidity=obj.get("humidity", 0)
        ))
    alerts = []

    device_alert_query = {
        "deviceInfo.devEui": dev_eui,
        "time": {"$gte": start_time, "$lte": end_time},
        "object.alarmStatus": True 
    }

    cursor_dev_alerts = mongo_collection.find(
        device_alert_query,
        projection={"time": 1, "object": 1}
    ).sort("time", pymongo.DESCENDING)

    dev_alert_docs = await cursor_dev_alerts.to_list(length=2000)

    for doc in dev_alert_docs:
        ts = doc["time"]
        if ts.tzinfo is None: ts = ts.replace(tzinfo=timezone.utc)
        ts_str = ts.astimezone(CHILE_TZ).isoformat()

        alerts.append(SmokeAlert(
            id=str(uuid.uuid4()),
            timestamp=ts_str,
            category="device",
            type="ALARMA SENSOR",
            message="El sensor ha detectado humo",
            severity="high"
        ))

    custom_alert_query = {
        "deviceInfo.devEui": dev_eui,
        "time": {"$gte": start_time, "$lte": end_time},
        "$or": [
            {"object.pm2p5": {"$gt": 150}},
            {"object.vocIndex": {"$gt": 400}}
        ]
    }

    cursor_custom = mongo_collection.find(
        custom_alert_query,
        projection={"time": 1, "object": 1}
    ).sort("time", pymongo.DESCENDING)

    custom_docs = await cursor_custom.to_list(length=100)

    for doc in custom_docs:
        obj = doc.get("object", {})
        ts = doc["time"]
        if ts.tzinfo is None: ts = ts.replace(tzinfo=timezone.utc)
        ts_str = ts.astimezone(CHILE_TZ).isoformat()

        pm25 = obj.get("pm2p5", 0)
        voc = obj.get("vocIndex", 0)

        if pm25 > 150:
             alerts.append(SmokeAlert(
                id=str(uuid.uuid4()),
                timestamp=ts_str,
                category="custom",
                type="Calidad Aire",
                message=f"PM2.5 Crítico: {pm25:.0f} µg/m³",
                severity="high"
            ))
        
        if voc > 400:
             alerts.append(SmokeAlert(
                id=str(uuid.uuid4()),
                timestamp=ts_str,
                category="custom",
                type="VOC",
                message=f"VOC Index alto: {voc:.0f}",
                severity="medium"
            ))
    alerts.sort(key=lambda x: x.timestamp, reverse=True)
    latest_doc = await mongo_collection.find_one(
        {"deviceInfo.devEui": dev_eui, "object": {"$type": "object"}},
        sort=[("time", pymongo.DESCENDING)]
    )
    current_val = SmokeObject(**latest_doc.get("object", {})) if latest_doc else None

    return SmokeDashboardResponse(
        deviceInfo=SmokeDeviceInfo(
            deviceName=device_pg.name,
            devEui=device_pg.dev_eui,
            centerName=device_pg.center.name,
            centerId=device_pg.center.id
        ),
        currentValues=current_val,
        history=history_points,
        alerts=alerts
    )