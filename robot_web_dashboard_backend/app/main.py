from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.time import router as time_router
from app.api.time_sync import router as time_sync_router
from app.api.monitor import router as monitor_router

# Khб»џi tбєЎo б»©ng dб»Ґng Backend
app = FastAPI(
    title="Robot Control System API",
    description="Backend API for Robot Control System",
    version="1.0.0"
)

# Cho phГ©p Frontend truy cбє­p Backend
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(192\.168\.\d+\.\d+|localhost|127\.0\.0\.1):8090$",
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
)


app.include_router(time_router, prefix="/api")
app.include_router(time_sync_router, prefix="/api")
app.include_router(monitor_router, prefix="/api")

# API kiб»ѓm tra trбєЎng thГЎi Backend
@app.get("/")
def read_root():
    return {
        "system": "Robot Control System",
        "backend": "running",
        "status": "OK"
    }


# API kiб»ѓm tra sб»©c khб»Џe hб»‡ thб»‘ng
@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }

