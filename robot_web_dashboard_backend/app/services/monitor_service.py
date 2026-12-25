
from datetime import datetime, timezone

from app.services.battery_service import process_battery_data


# Lưu dữ liệu Monitor mới nhất trong RAM
_latest_monitor_data = None

# Thời điểm Backend nhận dữ liệu gần nhất
_last_received_time = None


def update_monitor_data(data: dict):
    """
    Cập nhật dữ liệu Monitor mới nhất nhận từ Raspberry Pi.

    Nếu có dữ liệu ADC pin:
    - Backend tính điện áp.
    - Backend tính phần trăm pin.
    - Backend xác định trạng thái pin.
    """

    global _latest_monitor_data
    global _last_received_time

    # Tạo bản sao để không thay đổi dữ liệu đầu vào.
    monitor_data = dict(data)

    # ========================================================
    # XỬ LÝ DỮ LIỆU PIN
    # ========================================================

    battery_input = monitor_data.get("battery")

    if isinstance(battery_input, dict):
        adc_raw = battery_input.get("adc_raw")

        if adc_raw is not None:
            try:
                # Backend tính toán thông số pin từ ADC thô.
                battery_result = process_battery_data(adc_raw)

                # Giữ lại dữ liệu gốc và bổ sung kết quả tính toán.
                battery_data = dict(battery_input)
                battery_data.update(battery_result)

                monitor_data["battery"] = battery_data

            except (ValueError, TypeError) as error:
                # Dữ liệu ADC không hợp lệ.
                # Không để lỗi pin làm gián đoạn Monitor.
                battery_data = dict(battery_input)

                battery_data.update({
                    "voltage": None,
                    "percentage": None,
                    "estimated_runtime": None,
                    "status": "invalid",
                    "error": str(error)
                })

                monitor_data["battery"] = battery_data

    # ========================================================
    # CẬP NHẬT DỮ LIỆU MONITOR
    # ========================================================

    _latest_monitor_data = monitor_data

    _last_received_time = datetime.now(
        timezone.utc
    ).isoformat()

    return {
        "success": True,
        "message": "Đã nhận dữ liệu Monitor từ Raspberry Pi.",
        "received_at": _last_received_time
    }


def get_latest_monitor_data():
    """Trả về dữ liệu Monitor mới nhất."""

    return _latest_monitor_data


def get_monitor_status():
    """Trả về trạng thái tiếp nhận Monitor."""

    return {
        "data_available": _latest_monitor_data is not None,
        "last_received_at": _last_received_time
    }
