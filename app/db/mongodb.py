# app/db/mongodb.py
import motor.motor_asyncio
from app.core.config import settings
from motor.motor_asyncio import AsyncIOMotorCollection

# Variables globales que se inicializan al conectar
client: motor.motor_asyncio.AsyncIOMotorClient = None
db_energy: motor.motor_asyncio.AsyncIOMotorDatabase = None
db_fuel: motor.motor_asyncio.AsyncIOMotorDatabase = None
db_smoke: motor.motor_asyncio.AsyncIOMotorDatabase = None

async def connect_to_mongo():
    global client, db_energy, db_fuel, db_smoke
    print("Iniciando conexión a MongoDB...")
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGO_URL)
    
    # 1. Base de datos para Energía
    db_energy = client[settings.MONGO_DB_NAME]
    
    # 2. Base de datos para Combustible
    db_fuel = client[settings.MONGO_FUEL_DB_NAME] 
    # 3. Base de datos para Humo
    db_smoke = client[settings.MONGO_SMOKE_DB_NAME]
    
    print(f"Conectado a MongoDB. DB Energía: '{settings.MONGO_DB_NAME}', DB Combustible: '{settings.MONGO_FUEL_DB_NAME}', DB Humo: '{settings.MONGO_SMOKE_DB_NAME}'")

async def close_mongo_connection():
    global client
    if client:
        client.close()
        print("Desconectado de MongoDB.")

def get_mongo_energy_collection() -> AsyncIOMotorCollection:
    """ 
    [Requerida por general.py]
    Dependencia de FastAPI para obtener la colección de datos de Energía.
    """
    if db_energy is None:
        raise ConnectionError("La conexión a la DB de Energía no está inicializada.")
    print(f"Accediendo a DB ENERGÍA: {settings.MONGO_DB_NAME}, Colección: {settings.MONGO_COLLECTION_NAME}")
    return db_energy[settings.MONGO_COLLECTION_NAME]

# 2. DEPENDENCIA DE COMBUSTIBLE
def get_mongo_fuel_collection() -> AsyncIOMotorCollection:
    """ 
    [Requerida por general.py y fuel.py]
    Dependencia de FastAPI para obtener la colección de datos de Combustible.
    """
    if db_fuel is None:
        raise ConnectionError("La conexión a la DB de Combustible no está inicializada.")
    print(f"Accediendo a DB COMBUSTIBLE: {settings.MONGO_FUEL_DB_NAME}, Colección: {settings.MONGO_COLLECTION_NAME2}")
    return db_fuel[settings.MONGO_COLLECTION_NAME2]

# 3. DEPENDENCIA LEGACY/SINGLE (Si aún se usa en otros routers)
def get_mongo_collection() -> AsyncIOMotorCollection:
    """ 
    Dependencia genérica que devuelve la colección de ENERGÍA (usada típicamente por /energy/summary, etc.) 
    """
    if db_energy is None:
        raise ConnectionError("La conexión a la DB de Energía no está inicializada.")
    print(f"Accediendo a DB ENERGÍA (Legacy): {settings.MONGO_DB_NAME}, Colección: {settings.MONGO_COLLECTION_NAME}")
    return db_energy[settings.MONGO_COLLECTION_NAME] 

def get_mongo_smoke_collection() -> AsyncIOMotorCollection:
    """ 
    Dependencia para obtener la colección de datos de Humo/Calidad de Aire.
    Usa la misma DB 'combustible' por ahora, pero diferente colección.
    """
    if db_smoke is None:
        raise ConnectionError("La conexión a la DB (Combustible/Humo) no está inicializada.")
    
    print(f"Accediendo a DB: {settings.MONGO_SMOKE_DB_NAME}, Colección: {settings.MONGO_COLLECTION_NAME3}")
    return db_smoke[settings.MONGO_COLLECTION_NAME3]   