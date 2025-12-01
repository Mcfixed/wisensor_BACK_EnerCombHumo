import datetime
import pytz
import pymongo
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session, joinedload
from motor.motor_asyncio import AsyncIOMotorCollection
from typing import List, Dict
from enum import Enum

from app.db.database import get_db
# Asumo que tienes dos funciones de dependencia para MongoDB (Combustible y Energía)
from app.db.mongodb import get_mongo_fuel_collection, get_mongo_energy_collection 
from app.api.dependencies import get_current_active_user
from app.models import user as user_model
from app.models import center as center_model
from app.models.association import UserCompany
from app.models.device import Device, DeviceType
# Importar esquemas y modelos necesarios
from app.schemas.fuel import MongoSensorReading # Necesario para parsear datos de combustible
from app.schemas.general import ( # Asumo que aquí definiste los esquemas unificados
    MapViewUnifiedCenter, MapViewSensor, SensorType, CenterStatus , EnergyHistoryPoint, CenterEnergyHistoryResponse, CenterEnergyHistoryResponse, 
    HistorySeries, 
    HistoryPoint
)


CHILE_TZ = pytz.timezone("America/Santiago")

router = APIRouter()

# --- Funciones de Utilidad (Combustible) ---
def _calculate_tank_status(sensor_ok: bool, percentage: float | None) -> CenterStatus:
    """Calcula el estado del tanque (Combustible)"""
    if not sensor_ok: return CenterStatus.danger # Usamos 'danger' para sensor_ok=False
    p = percentage or 100.0 
    if p < 15: return CenterStatus.danger
    if p < 30: return CenterStatus.warning
    return CenterStatus.secure

# --- Funciones de Utilidad (Energía) ---
def _calculate_energy_status(consumption_kwh: float, sensor_ok: bool) -> CenterStatus:
    """Calcula el estado del sensor de energía (ejemplo basado en consumo)."""
    if not sensor_ok: return CenterStatus.danger
    # Ejemplo: Si el consumo diario es > 5000 kWh, emitir una advertencia
    if consumption_kwh > 5000: 
        return CenterStatus.warning
    return CenterStatus.secure

async def _get_energy_sensors_for_center(
    center_id: int, 
    mongo_energy_collection: AsyncIOMotorCollection,
    db: Session
) -> List[MapViewSensor]:
    
    devices_from_db = db.query(Device).filter(
        Device.center_id == center_id,
        Device.type == DeviceType.energia
    ).all()
    
    sensors_list: List[MapViewSensor] = []
    
    for device_pg in devices_from_db:
        # Consulta para calcular el consumo diario (últimas 24h)
        end_time = datetime.datetime.now(datetime.timezone.utc)
        start_time_1d = end_time - datetime.timedelta(days=1)

        base_query = {
            "deviceInfo.devEui": device_pg.dev_eui,
            "time": { "$gte": start_time_1d, "$lte": end_time },
            "object": { "$type": "object" }
        }
        projection_energy = {"_id": 0, "object.agg_activeEnergy": 1, "time": 1}
        
        first_doc = await mongo_energy_collection.find_one(
            base_query, projection=projection_energy, sort=[("time", pymongo.ASCENDING)]
        )
        last_doc = await mongo_energy_collection.find_one(
            base_query, projection=projection_energy, sort=[("time", pymongo.DESCENDING)]
        )
        
        consumption_kwh = 0.0
        sensor_is_ok = (last_doc is not None) # Suponemos OK si hay dato reciente
        
        if first_doc and last_doc:
            first_energy = first_doc.get("object", {}).get("agg_activeEnergy", 0)
            last_energy = last_doc.get("object", {}).get("agg_activeEnergy", 0)
            delta_wh = max(last_energy - first_energy, 0)
            consumption_kwh = delta_wh / 1000.0 # Wh a kWh

        sensor_status = _calculate_energy_status(consumption_kwh, sensor_is_ok)
        
        sensors_list.append(MapViewSensor(
            id=device_pg.dev_eui,
            name=device_pg.name,
            type=SensorType.energia,
            primaryValue=round(consumption_kwh, 2),
            primaryUnit="kWh",
            status=sensor_status,
            detailId=device_pg.dev_eui # El detailId es el dev_eui para la vista de detalle de Energía
        ))

    return sensors_list

# ----------------------------------------------------------------------
## ENDPOINT UNIFICADO: OBTENER RESUMEN GENERAL PARA EL MAPA
# ----------------------------------------------------------------------
@router.get(
    "/general_map_summary",
    response_model=List[MapViewUnifiedCenter],
    summary="Obtiene el resumen unificado para la vista de MAPA (Combustible y Energía)"
)
async def get_general_map_summary(
    db: Session = Depends(get_db),
    mongo_fuel_collection: AsyncIOMotorCollection = Depends(get_mongo_fuel_collection),
    mongo_energy_collection: AsyncIOMotorCollection = Depends(get_mongo_energy_collection),
    current_user: user_model.User = Depends(get_current_active_user)
):
    """
    Consolida la información de todos los sensores (combustible y energía) 
    del usuario en una vista centrada en el Centro, para ser utilizada en el mapa.
    """
    
    # 1. Obtener centros autorizados
    user_company_links = db.query(UserCompany).filter(UserCompany.user_id == current_user.id).all()
    if not user_company_links: return []
    allowed_company_ids = [link.company_id for link in user_company_links]

    centers_from_db = db.query(center_model.Center).filter(
        center_model.Center.company_id.in_(allowed_company_ids)
    ).all()
    
    response_list: List[MapViewUnifiedCenter] = []
    
    # 2. Iterar por cada centro y consolidar sensores
    for center_pg in centers_from_db:
        all_sensors: List[MapViewSensor] = []
        center_id_str = str(center_pg.id)
        
        # A. Obtener Sensores de COMBUSTIBLE
        fuel_devices = db.query(Device).filter(
            Device.center_id == center_pg.id,
            Device.type == DeviceType.combustible
        ).options(joinedload(Device.medidores)).all()
        
        for device_pg in fuel_devices:
            if not device_pg.medidores: continue
            
            # Obtener el último documento (el más reciente)
            latest_data_doc = await mongo_fuel_collection.find_one(
                {"deviceInfo.devEui": device_pg.dev_eui, "object": { "$type": "object" }},
                sort=[("time", pymongo.DESCENDING)]
            )
            mongo_object_dict = latest_data_doc.get("object", {}) if latest_data_doc else {}
            
            for medidor_pg in device_pg.medidores:
                key = medidor_pg.sensor_key
                sensor_data_dict = mongo_object_dict.get(key, {})
                sensor_is_ok = mongo_object_dict.get(f"{key}_ok", False)
                # Parsear datos de lectura de combustible
                sensor_reading = MongoSensorReading.model_validate(sensor_data_dict or {})
                
                tank_status_str = _calculate_tank_status(sensor_is_ok, sensor_reading.percentage).value
                
                # Mapear a MapViewSensor
                all_sensors.append(MapViewSensor(
                    id=f"{device_pg.dev_eui}-{key}",
                    name=medidor_pg.name,
                    type=SensorType.combustible,
                    primaryValue=sensor_reading.volume_L or 0.0,
                    primaryUnit="L",
                    status=CenterStatus(tank_status_str),
                    detailId=center_id_str # Para combustible, el detalle es por Center ID
                ))

        # B. Obtener Sensores de ENERGÍA
        energy_sensors = await _get_energy_sensors_for_center(
            center_pg.id, mongo_energy_collection, db
        )
        all_sensors.extend(energy_sensors)
        
        # 3. Determinar el estado general del centro (el peor estado)
        center_status = CenterStatus.secure
        if any(s.status == CenterStatus.danger for s in all_sensors):
             center_status = CenterStatus.danger
        elif any(s.status == CenterStatus.warning for s in all_sensors):
             center_status = CenterStatus.warning
        elif not all_sensors:
             center_status = CenterStatus.neutral


        location_str = "Ubicación no definida"
        if center_pg.latitude and center_pg.longitude:
            location_str = f"{center_pg.latitude:.4f}, {center_pg.longitude:.4f}"

        # 4. Crear la respuesta unificada final
        center_response = MapViewUnifiedCenter(
            id=center_id_str,
            name=center_pg.name,
            location=location_str,
            lat=center_pg.latitude,
            lng=center_pg.longitude,
            sensors=all_sensors,
            totalStatus=center_status
        )
        response_list.append(center_response)

    return response_list

@router.get(
    "/center/{center_id}/energy_history",
    response_model=CenterEnergyHistoryResponse,
    summary="Obtiene historial de LECTURAS (kWh) acumuladas por dispositivo"
)
async def get_center_energy_history(
    center_id: int,
    time_range: str = Query("24h", description="Rango de tiempo: 24h, 7d, 30d"),
    db: Session = Depends(get_db),
    mongo_energy_collection: AsyncIOMotorCollection = Depends(get_mongo_energy_collection),
    current_user: user_model.User = Depends(get_current_active_user)
):
    """
    Retorna la curva de lectura acumulada (Medidor) para cada dispositivo.
    Muestra el valor de 'agg_activeEnergy' a lo largo del tiempo.
    """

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
        Device.type == DeviceType.energia
    ).all()

    if not devices:
        return CenterEnergyHistoryResponse(consumptionHistory=[])

    end_time = datetime.datetime.now(datetime.timezone.utc)
    
    # Configuración de buckets (cantidad de puntos en el gráfico)
    if time_range == "24h":
        start_time = end_time - datetime.timedelta(hours=24)
        format_str = "%H:%M"
        num_buckets = 48 
    elif time_range == "7d":
        start_time = end_time - datetime.timedelta(days=7)
        format_str = "%d-%m %H:%M"
        num_buckets = 84 
    elif time_range == "30d":
        start_time = end_time - datetime.timedelta(days=30)
        format_str = "%d-%m"
        num_buckets = 60 
    else:
        start_time = end_time - datetime.timedelta(hours=24)
        format_str = "%H:%M"
        num_buckets = 48

    all_series: List[HistorySeries] = []

    for device in devices:
        pipeline = [
            # 1. Filtramos por dispositivo y fecha
            {"$match": {
                "deviceInfo.devEui": device.dev_eui, 
                "time": {"$gte": start_time, "$lte": end_time},
                "object.agg_activeEnergy": {"$exists": True}
            }},
            {"$sort": {"time": 1}},
            
            # 2. Agrupamos para reducir la cantidad de puntos (Downsampling)
            #    Aunque no restes, necesitas esto para no enviar 50,000 puntos al front
            {"$bucketAuto": {
                "groupBy": "$time", 
                "buckets": num_buckets, 
                "output": {
                    # Tomamos el ÚLTIMO valor registrado en este intervalo de tiempo
                    # Esto representa hasta dónde llegó el contador en ese momento
                    "reading_wh": {"$last": "$object.agg_activeEnergy"},
                    "time_bucket": {"$first": "$time"}
                }
            }},
            
            # 3. Proyección limpia: Solo pasamos el valor
            {"$project": {
                "time": "$time_bucket",
                "reading_wh": 1, # Pasamos el valor tal cual
                "_id": 0
            }}
        ]

        try:
            cursor = mongo_energy_collection.aggregate(pipeline)
            results = await cursor.to_list(length=None)
            
            points: List[HistoryPoint] = []
            
            for doc in results:
                time_utc = doc.get("time")
                reading_wh = doc.get("reading_wh", 0)
                
                # Convertir Wh a kWh directamente (sin restas)
                reading_kwh = reading_wh / 1000.0 
                
                if time_utc:
                    if time_utc.tzinfo is None: 
                        time_utc = time_utc.replace(tzinfo=datetime.timezone.utc)
                    
                    time_cl = time_utc.astimezone(CHILE_TZ)
                    time_label = time_cl.strftime(format_str)
                    
                    points.append(HistoryPoint(
                        time=time_label, 
                        value=round(reading_kwh, 2)
                    ))

            # IMPORTANTE: Asegúrate de que tu Frontend sepa manejar arrays vacíos si no hay datos
            all_series.append(HistorySeries(
                name=device.name,
                data=points
            ))

        except Exception as e:
            print(f"Error procesando historial de energía para {device.dev_eui}: {e}")
            continue

    return CenterEnergyHistoryResponse(consumptionHistory=all_series)