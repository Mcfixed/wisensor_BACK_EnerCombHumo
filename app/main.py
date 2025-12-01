from fastapi import FastAPI
from contextlib import asynccontextmanager
from app.db.mongodb import connect_to_mongo, close_mongo_connection
from app.api.endpoints import auth, fuel, users, devices, energy, centers, meter, general, smoke
from fastapi.middleware.cors import CORSMiddleware
# Evento de ciclo de vida para conectar y desconectar MongoDB al iniciar/apagar
@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_to_mongo()
    yield
    await close_mongo_connection()

app = FastAPI(
    title="API de Medidores de Energía",
    description="Una API para gestionar dispositivos y leer datos de MongoDB.",
    lifespan=lifespan
)
origins = [
    "http://localhost:5173",
    "http://localhost:3000",
    "http://localhost",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Incluir los routers
app.include_router(auth.router, prefix="/api", tags=["Auth"])
app.include_router(users.router, prefix="/api", tags=["Users & Companies"])
app.include_router(devices.router, prefix="/api", tags=["Devices"])
app.include_router(energy.router, prefix="/api/energy", tags=["Energy Data"])
app.include_router(fuel.router, prefix="/api/fuel", tags=["Fuel Data"])
app.include_router(centers.router, prefix="/api", tags=["Centers"])
app.include_router(meter.router, prefix="/api", tags=["Meters"])
app.include_router(general.router, prefix="/api/centers", tags=["General"])
app.include_router(general.router, prefix="/api/general", tags=["General"])
app.include_router(smoke.router, prefix="/api/smoke", tags=["Smoke & Air Quality"])


@app.get("/api/health")
def health_check():
    return {"status": "ok"}