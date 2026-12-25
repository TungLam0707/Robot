
"""
Cấu hình hệ thống pin Robot.

Cấu hình hiện tại:
- Pin LiPo 2S2P (2 nối tiếp 2 song song).
- Điện áp danh định mỗi cell: 3.7V.
- Điện áp đầy mỗi cell: 4.2V.
- ADC 12 bit, điện áp tham chiếu 3.3V.
- Mạch chia áp: 1/3.
"""

# ============================================================
# 1. CẤU HÌNH LOẠI PIN
# ============================================================

BATTERY_CHEMISTRY = "LiPo"

# Số cell mắc nối tiếp.
# 2S: điện áp toàn bộ bộ pin bằng điện áp một cell nhân 2.
CELL_SERIES_COUNT = 2

# Số cell mắc song song.
# 2P: dung lượng tăng gấp 2, điện áp không đổi.
CELL_PARALLEL_COUNT = 2

# Điện áp của một cell (V).
CELL_NOMINAL_VOLTAGE = 3.7
CELL_FULL_VOLTAGE = 4.2

# Điện áp thấp nhất quy ước để hiển thị 0%.
# Giá trị này có thể điều chỉnh theo loại pin thực tế.
CELL_EMPTY_VOLTAGE = 3.3

# Dung lượng một cell (mAh).
# Chưa xác định dung lượng pin thực tế nên để None.
# Khi biết dung lượng, nhập giá trị, ví dụ: 2200.
CELL_CAPACITY_MAH = None

# ============================================================
# 2. CẤU HÌNH ADC
# ============================================================

# Độ phân giải ADC: 12 bit.
# Giá trị ADC lớn nhất = 2^12 - 1 = 4095.
ADC_MAX_VALUE = 4095

# Điện áp tham chiếu ADC (V).
ADC_REFERENCE_VOLTAGE = 3.3

# ============================================================
# 3. CẤU HÌNH MẠCH CHIA ÁP
# ============================================================

# Mạch chia áp hiện tại:
# - Nhánh trên: 2 điện trở 10k nối tiếp = 20k.
# - Nhánh dưới: 1 điện trở 10k = 10k.
#
# V_ADC = V_BATTERY * 10 / (20 + 10)
#       = V_BATTERY / 3
#
# Vì vậy hệ số khôi phục điện áp pin là 3.
VOLTAGE_DIVIDER_RATIO = 3.0

# Công thức tính điện áp pin:
# battery_voltage = (adc_raw / 4095) * 3.3 * 3

# ============================================================
# 4. BẢNG ƯỚC LƯỢNG DUNG LƯỢNG THEO ĐIỆN ÁP
# ============================================================

# Bảng điện áp một cell (V) và phần trăm pin (%).
# Backend sẽ nội suy giữa các điểm gần nhất.
#
# Đây là bảng ước lượng ban đầu cho LiPo thông thường,
# không phải đường cong đo thực nghiệm của cell cụ thể.
#
# Khi thay loại pin hoặc có dữ liệu đo thực tế,
# chỉ cần cập nhật bảng này.

DISCHARGE_CURVE = [
    (3.30, 0),
    (3.50, 5),
    (3.60, 15),
    (3.65, 20),
    (3.70, 30),
    (3.75, 40),
    (3.80, 50),
    (3.85, 60),
    (3.90, 70),
    (3.95, 77),
    (4.00, 84),
    (4.05, 89),
    (4.10, 94),
    (4.15, 97),
    (4.20, 100),
]
