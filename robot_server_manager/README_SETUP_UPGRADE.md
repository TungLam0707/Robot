# Robot Server Manager: thiết lập máy mới

## Chạy ứng dụng
- Chạy `run_manager.bat`.
- Nếu đã có Python 3.12, ứng dụng ưu tiên dùng Python 3.12.
- Nếu chỉ có Python/Tkinter phiên bản khác, ứng dụng mở bằng runtime đó để người dùng chạy Fix Now.
- Nếu máy chưa có Python runtime nào, `run_manager.bat` thực hiện bootstrap tối thiểu Python 3.12.10 + Python Launcher. Đây là bước bắt buộc về mặt kỹ thuật vì ứng dụng Tkinter không thể chạy khi Windows chưa có Python runtime.
- Không có dịch vụ Robot nào tự khởi động cùng Windows.

## Thiết lập máy mới trong Server Manager
Mở nút **Thiết lập máy mới**:
1. **Python 3.12 + Python Launcher:** kiểm tra và cài đặt nếu thiếu. Fix Now tạo hoặc làm mới Backend `.venv`, cài `requirements.txt` và chạy `pip check`.
2. **Firewall:** Check kiểm tra 6 quy tắc inbound Private; Fix tự tạo lại quy tắc thiếu/sai, yêu cầu xác nhận UAC.
3. **SSH:** chọn Robot đã lưu, nhập username và mật khẩu Pi, tạo khóa Ed25519, cài public key vào `authorized_keys`, rồi xác minh lại bằng khóa. Mật khẩu không được ghi vào settings hoặc log.

## Firewall
- UDP 37020: Discovery
- TCP 8001: Backend API
- TCP 8090: Frontend
- TCP 8554: RTSP
- TCP 8888: HLS
- TCP 8889: WebRTC

Tất cả quy tắc được giới hạn ở Windows Firewall Profile `Private`.

## SSH
- SSH Setup dùng IP trong hồ sơ Robot đang chọn. Hồ sơ này là bản Robot Manager lưu lại từ quá trình nhận diện/Discovery.
- Khóa riêng mặc định: `%USERPROFILE%\.ssh\robot_backend_ed25519`
- Tên đăng nhập được lưu trong `config/settings.json`; mật khẩu chỉ dùng trong phiên thiết lập.
- `paramiko` được cài theo user vào Python 3.12 nếu chưa có để thực hiện bước cài public key.
- Host key lần đầu được lưu vào `%USERPROFILE%\.ssh\known_hosts`.

## Chỉnh sửa giao diện
- `gui/robot_server_manager.py`: mã giao diện Tkinter.
- `gui/robot_server_manager_support.py`: sự kiện, xử lý chức năng và widget thiết lập bổ sung.
- `gui/robot_server_manager.tcl`: thiết kế PAGE hiện tại. Các widget thiết lập mới được tạo động trong `support.py`, vì vậy chưa xuất hiện trong Tcl cho tới khi tái dựng giao diện PAGE ở bước sau.
