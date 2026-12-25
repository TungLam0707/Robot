
"""
Battery Service
---------------
Chuyển đổi giá trị ADC thành điện áp và phần trăm pin.

Raspberry Pi chỉ gửi ADC thô.
Backend chịu trách nhiệm tính toán thông số pin.
"""

from app.config.battery_config import (
    CELL_SERIES_COUNT,
    ADC_MAX_VALUE,
    ADC_REFERENCE_VOLTAGE,
    VOLTAGE_DIVIDER_RATIO,
    DISCHARGE_CURVE,
)


def calculate_battery_voltage(adc_raw: int) -> float:
    """
    Tính điện áp toàn bộ bộ pin từ giá trị ADC.

    Công thức:
    battery_voltage = (adc_raw / 4095) * 3.3 * 3

    Trong đó:
    - adc_raw: Giá trị ADC nhận từ Raspberry Pi.
    - 4095: Giá trị lớn nhất của ADC 12 bit.
    - 3.3: Điện áp tham chiếu ADC (V).
    - 3: Hệ số khôi phục điện áp do mạch chia áp 1/3.
    """

    if not isinstance(adc_raw, int) or isinstance(adc_raw, bool):
        raise ValueError("ADC value must be an integer")

    if adc_raw < 0 or adc_raw > ADC_MAX_VALUE:
        raise ValueError("ADC value is out of range")

    battery_voltage = (
        (adc_raw / ADC_MAX_VALUE)
        * ADC_REFERENCE_VOLTAGE
        * VOLTAGE_DIVIDER_RATIO
    )

    return round(battery_voltage, 2)


def calculate_battery_percentage(battery_voltage: float) -> int:
    """
    Tính phần trăm pin bằng nội suy tuyến tính.

    Điện áp toàn bộ bộ pin được chia cho số cell nối tiếp
    để lấy điện áp trung bình của một cell.
    """

    if CELL_SERIES_COUNT <= 0:
        raise ValueError("CELL_SERIES_COUNT must be greater than zero")

    cell_voltage = battery_voltage / CELL_SERIES_COUNT

    # Giới hạn phần trăm tại hai đầu bảng.
    if cell_voltage <= DISCHARGE_CURVE[0][0]:
        return 0

    if cell_voltage >= DISCHARGE_CURVE[-1][0]:
        return 100

    # Tìm hai điểm gần nhất để nội suy.
    for index in range(len(DISCHARGE_CURVE) - 1):
        voltage_low, percent_low = DISCHARGE_CURVE[index]
        voltage_high, percent_high = DISCHARGE_CURVE[index + 1]

        if voltage_low <= cell_voltage <= voltage_high:

            # Nội suy tuyến tính.
            ratio = (
                (cell_voltage - voltage_low)
                / (voltage_high - voltage_low)
            )

            percentage = (
                percent_low
                + ratio * (percent_high - percent_low)
            )

            return round(percentage)

    return 0


def get_battery_status(percentage: int) -> str:
    """
    Xác định trạng thái pin.
    """

    if percentage <= 10:
        return "critical"

    if percentage <= 20:
        return "low"

    return "normal"


def process_battery_data(adc_raw: int) -> dict:
    """
    Xử lý toàn bộ dữ liệu pin nhận từ Raspberry Pi.

    Trả về:
    - adc_raw: Giá trị ADC gốc.
    - voltage: Điện áp toàn bộ bộ pin (V).
    - percentage: Phần trăm pin (%).
    - estimated_runtime: Thời gian hoạt động ước lượng.
    - status: Trạng thái pin.
    """

    battery_voltage = calculate_battery_voltage(adc_raw)

    battery_percentage = calculate_battery_percentage(
        battery_voltage
    )

    return {
        "adc_raw": adc_raw,
        "voltage": battery_voltage,
        "percentage": battery_percentage,
        "estimated_runtime": None,
        "status": get_battery_status(battery_percentage),
    }
