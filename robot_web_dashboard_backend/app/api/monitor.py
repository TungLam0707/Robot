from fastapi import APIRouter, HTTPException

from app.services.monitor_service import (
    update_monitor_data,
    get_latest_monitor_data,
    get_monitor_status
)


router = APIRouter(
    prefix="/monitor",
    tags=["Monitor"]
)


# API nhận dữ liệu Monitor từ Raspberry Pi
@router.post("/")
def receive_monitor_data(data: dict):
    try:
        return update_monitor_data(data)

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Lỗi tiếp nhận dữ liệu Monitor: {error}"
        )


# API cung cấp dữ liệu Monitor mới nhất cho Dashboard
@router.get("/")
def read_monitor_data():
    data = get_latest_monitor_data()

    if data is None:
        return {
            "success": False,
            "message": "Chưa nhận được dữ liệu Monitor từ Raspberry Pi.",
            "data": None
        }

    return {
        "success": True,
        "data": data
    }


# API kiểm tra trạng thái Monitor
@router.get("/status")
def read_monitor_status():
    return get_monitor_status()