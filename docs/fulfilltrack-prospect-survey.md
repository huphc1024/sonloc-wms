# FulfillTrack · Bản đồ khảo sát khách tiềm năng

## Luồng đi khảo sát

1. Mở **Khảo sát khách hàng**, lọc theo khu vực hoặc trạng thái để xem các điểm đã lưu.
2. Thêm điểm bằng cách chọn trên bản đồ hoặc nhập vĩ độ/kinh độ. Khi ở ngoài thực địa, có thể bấm **Dùng vị trí của tôi** trên điện thoại và cấp quyền vị trí cho trình duyệt.
3. Nhập tên địa điểm và khu vực. Thêm địa chỉ, ghi chú, nhu cầu kho/vận chuyển và ngày quay lại nếu có.
4. Mở điểm từ bản đồ hoặc danh sách để cập nhật tiến độ. Khi ngừng theo dõi, chọn trạng thái **Đã lưu hồ sơ**. Các điểm này xem lại được qua bộ lọc trạng thái.

## Dữ liệu và quyền

- Trạng thái gồm **Mới**, **Đã khảo sát**, **Cần quay lại**, **Tiềm năng** và **Lưu trữ**. Nhu cầu chọn **Kho**, **Vận chuyển**, **Cả hai** hoặc **Chưa xác định**.
- Khu vực là tên nhóm do nhóm khảo sát tự đặt. Tìm theo tên, địa chỉ hoặc khu vực. Danh sách và ghim trên bản đồ hiển thị cùng tập kết quả.
- Admin tenant có quyền. Nhân viên cần được cấp trang **Khảo sát khách hàng**. Các điểm dùng chung trong doanh nghiệp đang đăng nhập. Dữ liệu ghi chú nằm trong DB tenant. Bản đồ nền chỉ nhận yêu cầu tải ảnh ô bản đồ.
- Gửi lại lần tạo với cùng mã yêu cầu và nội dung tạo không nhân đôi điểm. Khi hai người chỉnh cùng điểm, hệ thống yêu cầu tải lại bản mới trước khi lưu tiếp.
- Bản đồ nền sử dụng OpenStreetMap với ghi nguồn hiển thị. Có thể dùng danh sách và nhập tọa độ nếu ảnh bản đồ chưa tải. Định vị điện thoại cần HTTPS và thao tác cấp quyền của người dùng. Xem [chính sách ô bản đồ](https://operations.osmfoundation.org/policies/tiles/).

## Nghiệm thu

- Ghim điểm tại hai khu vực, lọc theo khu vực và trạng thái, tìm theo tên hoặc địa chỉ. Chọn một điểm từ danh sách và xác nhận tọa độ.
- Cập nhật đã khảo sát, ghi hẹn quay lại, lưu trữ rồi mở lại bằng bộ lọc.
- Chặn tài khoản thiếu quyền, tọa độ ngoài phạm vi và lượt lưu từ phiên bản cũ.
- Dùng trên màn hình điện thoại, thử quyền vị trí bị từ chối và ảnh bản đồ lỗi.
- Áp migration `107` trước khi triển khai API. Phần gợi ý ghép xe sẽ dùng dữ liệu địa điểm khi triển khai luồng vận tải tiếp theo.
