# Vẽ tuyến và sắp thứ tự điểm dừng

## Cấu hình Google Maps

1. Trong Google Cloud Console, liên kết billing cho project và bật **Maps JavaScript API** cùng **Routes API**.
2. Tạo key trình duyệt, giới hạn API ở Maps JavaScript API và giới hạn theo website. Thêm `http://127.0.0.1:4000/*` và `http://localhost:4000/*` nếu dùng cả hai khi phát triển, cùng domain Admin HTTPS khi triển khai. Đặt trong `WMS_GOOGLE_MAPS_BROWSER_KEY`.
3. Tạo key máy chủ, giới hạn API ở Routes API và giới hạn theo IP public tĩnh của máy chủ gọi ra Google khi triển khai. Đặt trong `WMS_GOOGLE_ROUTES_KEY`. Chỉ API máy chủ đọc key này.
4. Đặt hai biến trong môi trường API (file `.env` ở gốc khi chạy local, hoặc môi trường tenant khi triển khai) rồi khởi động lại API.

Hai API trên đủ cho bản đồ, tính đường bộ và gợi ý thứ tự điểm giao. Tìm địa chỉ và tự động gợi ý địa điểm cần API bổ sung nếu được triển khai sau.

## Chạy thử lập tuyến bằng OSRM

Đặt `WMS_ROUTING_PROVIDER=osrm` và `WMS_ROUTE_OSRM_URL` là địa chỉ gốc của dịch vụ OSRM hỗ trợ Route và Table, rồi khởi động lại API. Màn lập tuyến dùng Leaflet và nền OpenStreetMap khi bật chế độ này. Bản đồ tra cứu điểm khảo sát tiếp tục dùng key Google Maps đã cấu hình. Đổi `WMS_ROUTING_PROVIDER=google` để quay lại Google Routes.

## Luồng sử dụng

- **FulfillTrack.** Mở **Lập tuyến khảo sát**, thêm các điểm đã lưu từ danh sách và đổi thứ tự bằng nút lên/xuống. Có thể thêm điểm từ nhiều trang kết quả. Tuyến áp dụng cho phiên làm việc trên trang.
- **Chuyến giao hàng.** Trong **Tạo chuyến**, chọn đơn thủ công hoặc dùng nhóm ghép xe. Mở **Xem tuyến giao hàng**, đánh dấu kho xuất và điểm giao cho từng đơn trên bản đồ hoặc nhập tọa độ. Kho xuất luôn đứng đầu. Đổi thứ tự các đơn bằng nút lên/xuống. Chuyến tạo thành lưu thứ tự gửi vào, hiển thị cùng thứ tự ở chi tiết. Đổi vị trí đơn vẫn giữ kiểm tra tải của nhóm ghép xe; sửa số kiện hoặc đổi thành phần nhóm dùng quy tắc hiện hành.

## Quy tắc tuyến

- Điểm có tọa độ được đánh số theo thứ tự trong danh sách. Khi thiếu vị trí hoặc chưa tính được tuyến, bản đồ chỉ hiển thị các ghim đã đặt. Người điều phối đối chiếu vị trí điểm giao với lối xe vào.
- **Tính đường bộ** gửi từ 2 đến 25 cặp tọa độ theo thứ tự tới Google Routes API qua máy chủ, vẽ tuyến trên Google Maps kèm km và thời gian lái xe ước tính. Khi đổi tọa độ, thứ tự hoặc bỏ điểm, kết quả cũ hết hiệu lực.
- Quyền trang khảo sát hoặc quyền chuyến giao được kiểm như luồng hiện hành. Tuyến giao còn kiểm phạm vi kho. Điều phối đối chiếu giới hạn xe, giờ cấm và thời gian dừng thực tế.
- **Gợi ý thứ tự giao nhanh hơn** dùng Compute Route Matrix và giữ kho xuất ở đầu. Google tính phí ma trận theo số cặp điểm. Trong chi tiết chuyến nháp, điều phối có thể đổi và lưu thứ tự điểm giao. Hai lượt sửa đồng thời sẽ báo xung đột.
- Điều phối gán tài xế trước khi xuất phát. Tài xế mở **Vị trí tài xế** trên cổng nhân viên web qua HTTPS và tự bật chia sẻ. Điều phối thấy vị trí cập nhật trong chi tiết chuyến. Chia sẻ dừng khi tài xế bấm dừng hoặc rời màn hình. Khi mất kết nối, vị trí sau hai phút không còn hiển thị. Hệ thống lưu vị trí gần nhất và xóa khi chuyến giao xong.
- Cần migration 109 và 112, cùng cờ chuyến giao hàng của tenant.

## Tiêu chí nghiệm thu

| Ca | Kết quả |
| --- | --- |
| Chọn ba điểm khảo sát, đổi B và C | Danh sách và số trên ghim đổi thứ tự. Lượt tính lại vẽ tuyến theo thứ tự mới. |
| Chọn kho và hai SO từ nhóm ghép xe, đảo hai SO rồi tạo chuyến | Kho vẫn là điểm đầu, API xác nhận bản ghép và chi tiết chuyến trả đúng thứ tự mới. |
| SO thiếu tọa độ | Hiển thị cần đặt điểm, giữ luồng tạo chuyến hiện có và chặn tính đường bộ. |
| Google Routes trả tuyến hoặc báo lỗi | Vẽ theo hình học đường bộ và hiện km, thời gian cho kết quả hợp lệ. Khi lỗi, giữ các ghim và hiện trạng thái. |
