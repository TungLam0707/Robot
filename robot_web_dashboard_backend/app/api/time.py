
from fastapi import APIRouter

from app.services.time_service import (
    get_server_time,
    get_windows_time_status
)


router = APIRouter(
    prefix="/time",
    tags=["Time"]
)


# API đọc thời gian hiện tại của Backend
@router.get("/")
def read_server_time():
    return get_server_time()


# API đọc trạng thái đồng bộ Windows Time
@router.get("/status")
def read_time_status():
    return get_windows_time_status()
