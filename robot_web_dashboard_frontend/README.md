# ROBOT Web Dashboard - Giao diện điều khiển Robot

## 1. Cấu trúc thư mục

- `index.html`: Cấu trúc giao diện Dashboard.
- `css/style.css`: Thiết kế giao diện và bố cục tương thích với nhiều kích thước màn hình.
- `js/app.js`: Xử lý đồng hồ, tương tác giao diện, kết nối Backend và cấu hình Camera.

## 2. Hướng dẫn khởi động

1. Khởi động MediaMTX trên máy tính Windows.
2. Khởi động Robot Backend tại cổng `8001`.
3. Khởi động Frontend HTTP Server tại cổng `8090`.
4. Mở trình duyệt và truy cập địa chỉ Dashboard:

   `http://<IP_MAY_CHU_WINDOWS>:8090`

Dashboard tự động nhận diện hostname của máy chủ Windows thông qua địa chỉ đang được sử dụng trên trình duyệt.

Không cần sửa địa chỉ IP thủ công trong mã nguồn Frontend khi IP Windows thay đổi.

## 3. Cơ chế kết nối Camera

Hệ thống sử dụng kiến trúc kết nối như sau:

- Raspberry Pi truyền luồng hình ảnh H264 đến MediaMTX trên Windows thông qua giao thức RTSP.
- Raspberry Pi tự tìm địa chỉ IP Windows bằng cơ chế LAN Discovery.
- Frontend tự tạo địa chỉ trình phát WebRTC dựa trên hostname của Dashboard đang mở trên trình duyệt.

Địa chỉ WebRTC của MediaMTX:

`http://<IP_MAY_CHU_WINDOWS>:8889/camera`

Không cần cấu hình IP thủ công trong `index.html` hoặc `js/app.js`.

## 4. Yêu cầu kết nối mạng

- Máy tính Windows và Raspberry Pi phải kết nối cùng mạng LAN.
- Windows Discovery Server phải được khởi động.
- Raspberry Pi phải chạy Discovery Client để tìm máy chủ Windows.

Các cổng mạng sử dụng:

| Cổng | Giao thức | Chức năng |
|---|---|---|
| 37020 | UDP | Tìm kiếm và nhận diện thiết bị (Discovery) |
| 8001 | TCP | Giao tiếp với Backend API |
| 8090 | TCP | Truy cập giao diện Dashboard |
| 8554 | TCP | Truyền luồng hình ảnh RTSP |
| 8889 | TCP | Truyền hình ảnh WebRTC |

## 5. Những chức năng chưa hoàn thiện

- Joystick và các nút điều khiển hiện mới xử lý tương tác trên giao diện.
- Chức năng gửi lệnh điều khiển chuyển động đến Raspberry Pi chưa được tích hợp.
- Một số thông số Telemetry và dung lượng pin vẫn có thể sử dụng dữ liệu minh họa.
- Trình phát MediaMTX tích hợp sẵn đang được sử dụng trong giai đoạn đầu. Có thể thay thế bằng trình phát WHEP riêng trong các phiên bản tiếp theo.

## 6. Định hướng phát triển

- Tích hợp gửi và nhận lệnh điều khiển Robot theo thời gian thực.
- Hoàn thiện hệ thống giám sát Telemetry và dung lượng pin.
- Phát triển khả năng kết nối qua Internet và truy cập từ xa.
- Xây dựng trình phát WHEP riêng nếu cần thiết.
- Hoàn thiện cơ chế tự động khởi động các dịch vụ khi bật nguồn hệ thống.

## 7. Lưu ý khi triển khai

- Khi truy cập Dashboard từ thiết bị khác trong mạng LAN, sử dụng địa chỉ IP hiện tại của máy chủ Windows.
- Frontend tự nhận diện hostname để tạo địa chỉ Backend và Camera tương ứng.
- Nếu triển khai Dashboard qua HTTPS, cần cấu hình HTTPS/WHEP đồng bộ để tránh lỗi Mixed Content do trình duyệt chặn kết nối HTTP từ trang HTTPS.