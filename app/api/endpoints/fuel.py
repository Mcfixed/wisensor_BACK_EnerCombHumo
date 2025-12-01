from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from motor.motor_asyncio import AsyncIOMotorCollection
from typing import List, Dict
import datetime
import pytz
import pymongo
from enum import Enum

from app.db.database import get_db
from app.db.mongodb import get_mongo_fuel_collection
from app.api.dependencies import get_current_active_user
from app.models import user as user_model
from app.models import center as center_model
from app.models.association import UserCompany
from app.models.device import Device, DeviceType
from app.schemas.fuel import (
    FuelCenter, FuelTank, FuelSensorData, MongoSensorReading, 
    MapViewCenter, MapViewTank, TankStatus, MongoLocation,
    CenterHistoryResponse, TankHistory, HistoryPoint
)

CHILE_TZ = pytz.timezone("America/Santiago")

router = APIRouter()

class TimeRange(str, Enum):
    h24 = "24h"
    d7 = "7d"
    d30 = "30d"

def _get_center_status(tanks: List[FuelTank]) -> str:
    if not tanks: return 'neutral'
    has_error = any(not tank.sensor.sensor_ok for tank in tanks)
    if has_error: return 'danger'
    low_inventory = any(tank.sensor.percentage < 20 for tank in tanks)
    if low_inventory: return 'warning'
    return 'secure'

def _calculate_tank_status(sensor_ok: bool, percentage: float | None) -> TankStatus:
    if not sensor_ok: return TankStatus.critical
    p = percentage or 100.0 
    if p < 15: return TankStatus.critical
    if p < 30: return TankStatus.warning
    return TankStatus.normal


# 1. ENDPOINT PARA LA VISTA DE LISTA (LEGACY)
@router.get(
    "/summary",
    response_model=List[FuelCenter],
    summary="Obtiene un resumen de todos los centros de combustible (Vista Lista)"
)
async def get_fuel_summary(
    db: Session = Depends(get_db),
    mongo_collection: AsyncIOMotorCollection = Depends(get_mongo_fuel_collection),
    current_user: user_model.User = Depends(get_current_active_user),
    time_range: TimeRange = TimeRange.h24
):
    user_company_links = db.query(UserCompany).filter(UserCompany.user_id == current_user.id).all()
    if not user_company_links: return []
    allowed_company_ids = [link.company_id for link in user_company_links]

    centers_from_db = db.query(center_model.Center).filter(center_model.Center.company_id.in_(allowed_company_ids)).all()
    response_list = []

    for center_pg in centers_from_db:
        center_tanks: List[FuelTank] = []
        center_id_str = str(center_pg.id)

        devices_from_db = db.query(Device).filter(
            Device.center_id == center_pg.id,
            Device.type == DeviceType.combustible
        ).options(joinedload(Device.medidores)).all()
        
        for device_pg in devices_from_db:
            if not device_pg.medidores: continue

            latest_data_doc = await mongo_collection.find_one(
                {"deviceInfo.devEui": device_pg.dev_eui, "object": { "$type": "object" }},
                sort=[("time", pymongo.DESCENDING)]
            )
            if not latest_data_doc: continue

            try:
                mongo_object_dict = latest_data_doc.get("object", {})
                mongo_rx_info_list = latest_data_doc.get("rxInfo", [])
                last_update_iso = latest_data_doc.get("time").isoformat()
                lat, lon = 0.0, 0.0
                if mongo_rx_info_list and mongo_rx_info_list[0].get("location"):
                    loc_data = MongoLocation.model_validate(mongo_rx_info_list[0]["location"])
                    lat, lon = loc_data.latitude, loc_data.longitude
            except Exception: continue

            for medidor_pg in device_pg.medidores:
                key = medidor_pg.sensor_key
                sensor_data_dict = mongo_object_dict.get(key, {})
                sensor_is_ok = mongo_object_dict.get(f"{key}_ok", False)
                sensor_reading = MongoSensorReading.model_validate(sensor_data_dict or {})

                sensor_api = FuelSensorData(
                    volume_L=sensor_reading.volume_L or 0.0,
                    percentage=sensor_reading.percentage or 0.0,
                    pressure_Bar=sensor_reading.pressure_Bar or 0.0,
                    sensor_ok=sensor_is_ok,
                    lastUpdate=last_update_iso,
                    latitude=lat, longitude=lon
                )
                tank_api = FuelTank(
                    id=f"{device_pg.dev_eui}-{key}",
                    name=medidor_pg.name,
                    capacity=medidor_pg.capacity,
                    fuelType=medidor_pg.fuel_type,
                    sensor=sensor_api,
                    centerId=center_id_str
                )
                center_tanks.append(tank_api)

        location_str = "Ubicación no definida"
        if center_pg.latitude and center_pg.longitude:
            location_str = f"{center_pg.latitude}, {center_pg.longitude}"

        center_response = FuelCenter(
            id=center_id_str,
            name=center_pg.name,
            location=location_str,
            status=_get_center_status(center_tanks),
            tanks=center_tanks,
            totalCapacity=sum(t.capacity for t in center_tanks),
            currentInventory=sum(t.sensor.volume_L for t in center_tanks)
        )
        response_list.append(center_response)

    return response_list


# 2. ENDPOINT PARA LA VISTA DE MAPA (EL QUE FALTABA)
@router.get(
    "/map_summary",
    response_model=List[MapViewCenter],
    summary="Obtiene el resumen para la vista de MAPA (GeneralC)"
)
async def get_map_summary(
    db: Session = Depends(get_db),
    mongo_collection: AsyncIOMotorCollection = Depends(get_mongo_fuel_collection),
    current_user: user_model.User = Depends(get_current_active_user)
):
    user_company_links = db.query(UserCompany).filter(UserCompany.user_id == current_user.id).all()
    if not user_company_links: return []
    allowed_company_ids = [link.company_id for link in user_company_links]

    centers_from_db = db.query(center_model.Center).filter(center_model.Center.company_id.in_(allowed_company_ids)).all()
    response_list = []

    for center_pg in centers_from_db:
        center_tanks: List[MapViewTank] = []
        center_id_str = str(center_pg.id)

        devices_from_db = db.query(Device).filter(
            Device.center_id == center_pg.id,
            Device.type == DeviceType.combustible
        ).options(joinedload(Device.medidores)).all()
        
        for device_pg in devices_from_db:
            if not device_pg.medidores: continue

            latest_data_doc = await mongo_collection.find_one(
                {"deviceInfo.devEui": device_pg.dev_eui, "object": { "$type": "object" }},
                sort=[("time", pymongo.DESCENDING)]
            )
            
            mongo_object_dict = latest_data_doc.get("object", {}) if latest_data_doc else {}
            last_update_iso = latest_data_doc.get("time").isoformat() if latest_data_doc else datetime.datetime.now().isoformat()
            
            for medidor_pg in device_pg.medidores:
                key = medidor_pg.sensor_key
                sensor_data_dict = mongo_object_dict.get(key, {})
                sensor_is_ok = mongo_object_dict.get(f"{key}_ok", False)
                sensor_reading = MongoSensorReading.model_validate(sensor_data_dict or {})
                
                tank_status = _calculate_tank_status(sensor_is_ok, sensor_reading.percentage)

                tank_api = MapViewTank(
                    id=f"{device_pg.dev_eui}-{key}",
                    name=medidor_pg.name,
                    currentLevel=sensor_reading.volume_L or 0.0,
                    capacity=medidor_pg.capacity,
                    fuelType=medidor_pg.fuel_type,
                    status=tank_status,
                    lastUpdate=last_update_iso
                )
                center_tanks.append(tank_api)

        location_str = f"Ubicación de {center_pg.name}"
        if center_pg.latitude and center_pg.longitude:
            location_str = f"{center_pg.latitude:.4f}, {center_pg.longitude:.4f}"

        center_response = MapViewCenter(
            id=center_id_str,
            name=center_pg.name,
            location=location_str,
            lat=center_pg.latitude,
            lng=center_pg.longitude,
            tanks=center_tanks
        )
        response_list.append(center_response)

    return response_list


# 3. ENDPOINT PARA HISTORIAL (GRAFICOS)
@router.get(
    "/center/{center_id}/history",
    response_model=CenterHistoryResponse,
    summary="Obtiene historial optimizado (agregado) para gráficos de un centro"
)
async def get_center_history(
    center_id: int,
    time_range: str = Query("24h", description="24h, 7d, 30d"),
    db: Session = Depends(get_db),
    mongo_collection: AsyncIOMotorCollection = Depends(get_mongo_fuel_collection),
    current_user: user_model.User = Depends(get_current_active_user)
):
    user_company_links = db.query(UserCompany).filter(UserCompany.user_id == current_user.id).all()
    allowed_company_ids = [link.company_id for link in user_company_links]
    
    center_pg = db.query(center_model.Center).filter(
        center_model.Center.id == center_id,
        center_model.Center.company_id.in_(allowed_company_ids)
    ).first()
    
    if not center_pg:
        raise HTTPException(status_code=404, detail="Centro no encontrado o sin acceso")

    devices = db.query(Device).filter(
        Device.center_id == center_id,
        Device.type == DeviceType.combustible
    ).options(joinedload(Device.medidores)).all()

    vol_data: Dict[str, List[HistoryPoint]] = {}
    press_data: Dict[str, List[HistoryPoint]] = {}
    perc_data: Dict[str, List[HistoryPoint]] = {}
    tanks_metadata: Dict[str, dict] = {}

    end_time = datetime.datetime.now(datetime.timezone.utc)
    num_buckets = 1000
    
    if time_range == "24h":
        start_time = end_time - datetime.timedelta(hours=24)
        format_str = "%H:%M"
    elif time_range == "7d":
        start_time = end_time - datetime.timedelta(days=7)
        format_str = "%d-%m %H:%M"
    elif time_range == "30d":
        start_time = end_time - datetime.timedelta(days=30)
        format_str = "%d-%m"
    else:
        start_time = end_time - datetime.timedelta(hours=24)
        format_str = "%H:%M"

    for dev in devices:
        if not dev.medidores: continue

        sensor_map = {}
        for meter in dev.medidores:
            tank_id = f"{dev.dev_eui}-{meter.sensor_key}"
            sensor_map[meter.sensor_key] = tank_id
            tanks_metadata[tank_id] = {"name": meter.name, "fuelType": meter.fuel_type}
            vol_data[tank_id] = []
            press_data[tank_id] = []
            perc_data[tank_id] = []

        match_stage = {
            "$match": {
                "deviceInfo.devEui": dev.dev_eui,
                "time": {"$gte": start_time, "$lte": end_time},
                "object": {"$type": "object"}
            }
        }

        output_stage = {"time": {"$first": "$time"}}
        for sensor_key in sensor_map.keys():
            output_stage[f"{sensor_key}_vol"] = {"$avg": f"$object.{sensor_key}.volume_L"}
            output_stage[f"{sensor_key}_pres"] = {"$avg": f"$object.{sensor_key}.pressure_Bar"}
            output_stage[f"{sensor_key}_perc"] = {"$avg": f"$object.{sensor_key}.percentage"}

        pipeline = [
            match_stage,
            {"$bucketAuto": {"groupBy": "$time", "buckets": num_buckets, "output": output_stage}},
            {"$sort": {"time": 1}}
        ]

        try:
            cursor = mongo_collection.aggregate(pipeline)
            results = await cursor.to_list(length=None)

            for doc in results:
                time_utc = doc.get("time")
                if not time_utc: continue
                if time_utc.tzinfo is None: time_utc = time_utc.replace(tzinfo=datetime.timezone.utc)
                time_cl = time_utc.astimezone(CHILE_TZ)
                time_label = time_cl.strftime(format_str)

                for sensor_key, tank_id in sensor_map.items():
                    v_val = doc.get(f"{sensor_key}_vol")
                    p_val = doc.get(f"{sensor_key}_pres")
                    pct_val = doc.get(f"{sensor_key}_perc")

                    if v_val is not None: vol_data[tank_id].append(HistoryPoint(time=time_label, value=round(v_val, 2)))
                    if p_val is not None: press_data[tank_id].append(HistoryPoint(time=time_label, value=round(p_val, 3)))
                    if pct_val is not None: perc_data[tank_id].append(HistoryPoint(time=time_label, value=round(pct_val, 1)))

        except Exception as e:
            print(f"Error agregando historial: {e}")
            continue

    resp_vol = [TankHistory(tankId=tid, tankName=meta["name"], fuelType=meta["fuelType"], data=vol_data.get(tid, [])) for tid, meta in tanks_metadata.items()]
    resp_pres = [TankHistory(tankId=tid, tankName=meta["name"], fuelType=meta["fuelType"], data=press_data.get(tid, [])) for tid, meta in tanks_metadata.items()]
    resp_perc = [TankHistory(tankId=tid, tankName=meta["name"], fuelType=meta["fuelType"], data=perc_data.get(tid, [])) for tid, meta in tanks_metadata.items()]

    return CenterHistoryResponse(volumeHistory=resp_vol, pressureHistory=resp_pres, percentageHistory=resp_perc)