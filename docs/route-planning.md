# Vẽ tuyến và sắp thứ tự điểm dừng

## Luồng sử dụng

- **FulfillTrack.** Mở **Lập tuyến khảo sát**, thêm các điểm đã lưu từ danh sách và đổi thứ tự bằng nút lên/xuống. Có thể thêm điểm từ nhiều trang kết quả. Tuyến áp dụng cho phiên làm việc trên trang.
- **Chuyến giao hàng.** Trong **Tạo chuyến**, chọn đơn thủ công hoặc dùng nhóm ghép xe. Mở **Xem tuyến giao hàng**, đánh dấu kho xuất và điểm giao cho từng đơn trên bản đồ hoặc nhập tọa độ. Kho xuất luôn đứng đầu. Đổi thứ tự các đơn bằng nút lên/xuống. Chuyến tạo thành lưu thứ tự gửi vào, hiển thị cùng thứ tự ở chi tiết. Đổi vị trí đơn vẫn giữ kiểm tra tải của nhóm ghép xe; sửa số kiện hoặc đổi thành phần nhóm dùng quy tắc hiện hành.

## Quy tắc tuyến

- Điểm có tọa độ được đánh số theo thứ tự trong danh sách. Khi thiếu vị trí hoặc chưa tính được tuyến, bản đồ chỉ hiển thị các ghim đã đặt. Người điều phối đối chiếu vị trí điểm giao với lối xe vào.
- **Tính đường bộ** gửi từ 2 đến 25 cặp tọa độ theo đúng thứ tự tới dịch vụ OSRM được cấu hình ở API tenant. Hệ thống vẽ hình học chi tiết do OSRM trả về, kèm tổng km và thời gian lái xe ước tính. Khi đổi vị trí, đổi thứ tự hoặc bỏ điểm, kết quả cũ bị xóa. [Đặc tả Route Service của OSRM](https://project-osrm.org/docs/v5.24.0/api/#route-service)
- API gửi tọa độ khi người dùng bấm **Tính đường bộ**. Quyền trang khảo sát hoặc quyền chuyến giao được kiểm như luồng hiện hành. Tuyến giao còn kiểm phạm vi kho. Đặt `WMS_ROUTE_OSRM_URL` thành URL HTTP(S) của dịch vụ OSRM đã được chọn. Khi biến trống, màn hình báo thiếu cấu hình. Hồ sơ `driving` cung cấp tuyến lái xe theo dữ liệu của nhà cung cấp. Điều phối cần đối chiếu giới hạn xe, giờ cấm và thời gian dừng thực tế.
- Bản đầu lưu thứ tự đơn khi tạo chuyến qua thứ tự điểm giao hiện có. Tọa độ và đường vẽ dùng để xem trước trên màn lập tuyến. Không cần migration. Theo dõi GPS, tự tối ưu thứ tự và chỉnh tuyến chuyến đã lưu thuộc phạm vi riêng.

## Tiêu chí nghiệm thu

| Ca | Kết quả |
| --- | --- |
| Chọn ba điểm khảo sát, đổi B và C | Danh sách và số trên ghim đổi thứ tự. Lượt tính lại vẽ tuyến theo thứ tự mới. |
| Chọn kho và hai SO từ nhóm ghép xe, đảo hai SO rồi tạo chuyến | Kho vẫn là điểm đầu, API xác nhận bản ghép và chi tiết chuyến trả đúng thứ tự mới. |
| SO thiếu tọa độ | Hiển thị cần đặt điểm, giữ luồng tạo chuyến hiện có và chặn tính đường bộ. |
| OSRM trả tuyến hoặc báo lỗi | Vẽ theo hình học đường bộ và hiện km, thời gian cho kết quả hợp lệ. Khi lỗi, giữ các ghim và hiện trạng thái. |
