# Robot Server Manager

Ứng dụng Windows để quản lý thủ công các dịch vụ Robot Server và kết nối Raspberry Pi.

## Chạy ứng dụng

1. Cài Python 3.12 bản 64-bit và bật Python Launcher.
2. Mở `run_manager.bat`.
3. Ứng dụng không tự khởi động dịch vụ khi Windows bật máy và không tự dừng dịch vụ khi đóng cửa sổ.

## Cấu trúc dự án

- `main.py`: điểm khởi chạy ứng dụng.
- `run_manager.bat`: khởi chạy ẩn bằng Python 3.12 (`pyw`).
- `gui/robot_server_manager.py`: giao diện Tkinter được PAGE sinh mã.
- `gui/robot_server_manager.tcl`: file thiết kế gốc, mở bằng PAGE để chỉnh bố cục.
- `gui/robot_server_manager_support.py`: liên kết nút, trạng thái, kiểm tra môi trường và thao tác nền.
- `core/process_manager.py`: quản lý Discovery, Backend, Frontend và MediaMTX.
- `core/robot_manager.py`: lưu hồ sơ Robot theo ID ổn định.
- `core/video_manager.py`: kiểm tra RTSP và điều khiển camera Pi qua SSH.
- `core/requirements_checker.py`: module kiểm tra môi trường mở rộng dạng độc lập; màn hình GUI hiện sử dụng bộ kiểm tra tích hợp trong `gui/robot_server_manager_support.py`.
- `config/settings.json`: đường dẫn Robot Root, RTSP, SSH và chu kỳ cập nhật.
- `data/robots.json`: hồ sơ Robot đã lưu.
- `logs/`: nhật ký từng dịch vụ và Process Manager.

## Chỉnh sửa giao diện thủ công

**File thiết kế PAGE chính thức:** `gui/robot_server_manager.tcl`

Mở file này bằng PAGE để sửa giao diện, sau đó lưu mã Python được PAGE sinh ra tại:

`gui/robot_server_manager.py`

Không đổi tên các widget đang được liên kết trong `gui/robot_server_manager_support.py` nếu chưa cập nhật phần liên kết tương ứng.

Có thể chỉnh màu sắc, font và cách hiển thị trạng thái trong hàm `_apply_theme()` và `_apply_refresh()` của `gui/robot_server_manager_support.py`.

Tách biệt:
- Chỉnh bố cục, vị trí, kích thước widget: sửa bằng PAGE.
- Chỉnh hành vi nút và xử lý dữ liệu: sửa `robot_server_manager_support.py`.
- Chỉnh cách khởi động/dừng dịch vụ: sửa `core/process_manager.py`.

Nên sao lưu file trước khi chỉnh sửa lớn.

## Cấu hình

Mở `config/settings.json`:
- `robot_root`: thư mục chứa `robot_web_dashboard_backend`, `robot_web_dashboard_frontend` và `mediamtx`.
- `video_rtsp_url`: địa chỉ RTSP mà Windows kiểm tra.
- `ssh_user`, `ssh_key`: tài khoản và khóa SSH của Raspberry Pi.
- `robots_file`: vị trí lưu hồ sơ Robot.
- `refresh_interval_ms`: chu kỳ cập nhật trạng thái.

Trong `data/robots.json`, ID quản lý của Pi hiện tại là `robot-01`; hostname vẫn là `robot-pi2`. Cập nhật `ip` khi địa chỉ Pi thay đổi. Giữ nguyên ID nếu muốn giữ định danh qua các lần chạy.

## Chức năng

- Start All / Stop All / Restart All theo đúng thứ tự phụ thuộc.
- Quản lý hồ sơ Robot: thêm, sửa, xóa, chọn Robot; ID được giữ ổn định. Mỗi thời điểm chọn một Robot để điều khiển.
- Điều khiển riêng Discovery, Backend, Frontend và MediaMTX.
- Trạng thái dịch vụ có PID, cập nhật nền để giao diện không bị treo.
- Mở log riêng của từng dịch vụ Windows.
- Stream Video kiểm tra luồng RTSP; ON/RST/OFF gửi lệnh SSH tới `robot-camera.service`.
- Log/CMD của hàng Stream Video không thực hiện thao tác; CMD của các dịch vụ Windows cũng đang để trống.
- Kiểm tra Python 3.12, Tkinter và package theo `robot_web_dashboard_backend/requirements.txt`.
- Fix Now đồng bộ package bằng Python thuộc Backend `.venv`.
- Fix Manual hiển thị lệnh PowerShell sử dụng đúng Backend `.venv`.

## Yêu cầu bên ngoài

- Windows 10/11 64-bit.
- Python 3.12 64-bit và Python Launcher.
- Backend `.venv` tại `robot_web_dashboard_backend\\.venv`.
- Các thư mục Backend, Frontend và MediaMTX đúng như `robot_root`.
- OpenSSH Client nếu cần điều khiển Pi qua SSH.

Ứng dụng chỉ quản lý tiến trình khi người dùng bấm nút. Không tạo tác vụ tự khởi động dịch vụ khi Windows boot.


## Quy chuẩn hồ sơ Robot

Mỗi hồ sơ được quản lý bằng `id` cố định và chỉ gắn với một địa chỉ `ip` cùng một phương thức `connection`. Cặp IP + phương thức kết nối không được trùng với hồ sơ khác.
Các trường chuẩn: `id`, `hostname`, `user`, `ip`, `connection`, `enabled`, tùy chọn `ssh_key`.
Ví dụ:

```json
{
  "id": "robot-01",
  "hostname": "robot-pi2",
  "user": "robot",
  "ip": "192.168.1.118",
  "connection": "LAN",
  "enabled": true
}
```

Nếu cùng một Pi có LAN và Wi-Fi, tạo hai hồ sơ ID riêng, mỗi hồ sơ có IP và connection tương ứng.
Các trường cũ `name` và `network` được tự động chuyển sang `hostname` và `connection` khi mở ứng dụng.


## Trạng thái thiết bị Discovery và điều phối nhiều Robot

Menu chọn Robot chia thành hai nhóm:
- `Khả dụng | Chưa kết nối`: thiết bị đang được Discovery nhìn thấy nhưng chưa có hồ sơ trùng IP + Connection. Chọn mục này để mở form thêm hồ sơ với thông tin được điền sẵn; người dùng xác nhận ID trước khi lưu.
- `Khả dụng/Không khả dụng | Đã lưu`: các hồ sơ đã lưu, vẫn được giữ lại kể cả khi thiết bị offline.

### Giao kèo snapshot Discovery

Module Discovery Windows cần ghi file `config/discovered_devices.json` dạng:

```json
{
  "devices": [
    {
      "device_id": "robot-01",
      "hostname": "robot-pi2",
      "user": "robot",
      "ip": "192.168.1.118",
      "connection": "LAN",
      "last_seen": 1790000000,
      "online": true
    }
  ]
}
```

`last_seen` là Unix timestamp giây (hoặc mili giây); thiết bị quá 20 giây không cập nhật sẽ bị coi là offline. Đây là adapter/giao kèo trung gian. Discovery hiện tại chưa được tích hợp trực tiếp vì chưa có mã nguồn thư mục Discovery và `config/discovery_state.json` để ánh xạ chính xác.

### Nền tảng đa Robot

`RobotControlManager` tạo luồng tác vụ riêng theo Robot ID: các Robot khác ID có thể xử lý song song, các tác vụ của cùng ID được xếp tuần tự. Đây mới là lớp điều phối lệnh nền. Điều khiển nhiều Robot hoàn chỉnh và chọn video theo luồng vẫn cần tích hợp backend, cấu hình stream path duy nhất cho từng Robot, Pi publisher và Frontend.

## Thêm hồ sơ từ thiết bị Discovery

Trong cửa sổ **Thiết lập máy mới**, nút **Thêm hồ sơ** mở danh sách thiết bị đang
được Discovery nhận diện. Người dùng chọn một thiết bị và chỉ nhập phần hậu tố
ID sau tiền tố cố định `robot-` (ví dụ nhập `01` để tạo `robot-01`). Hostname,
user, IP và kiểu kết nối được lấy từ bản ghi Discovery, không nhập thủ công.
Discovery cần chạy trước khi mở/làm mới danh sách.

Bộ chọn hiện đọc snapshot qua `core/discovery_bridge.py` tại
`config/discovered_devices.json`. Đây là điểm nối tạm theo giao kèo dữ liệu;
phải ánh xạ vào Registry/state thực tế của Windows Discovery sau khi tích hợp
thư mục Discovery và `config/discovery_state.json` của hệ thống đang chạy.

SSH: nút mở SSH nay cho phép OpenSSH hỏi mật khẩu nếu chưa có khóa riêng, thay
vì bắt buộc có khóa và dùng `BatchMode=yes`. Thiết lập khóa SSH riêng vẫn được
khuyến nghị để điều khiển tự động không cần nhập mật khẩu.
