from fastapi import APIRouter, HTTPException

from app.services.robot_time_sync_service import (
    trigger_robot_time_sync
)


router = APIRouter(
    prefix="/time",
    tags=["Time"]
)


# API yêu cầu Raspberry Pi đồng bộ thời gian
@router.post("/sync")
def sync_robot_time():
    try:
        return trigger_robot_time_sync()

    except RuntimeError as error:
        raise HTTPException(
            status_code=500,
            detail=str(error)
        )