# Khách tự thiết lập kho đầu tiên

Sau khi đổi mật khẩu lần đầu, Admin doanh nghiệp mở **Tổng quan dịch vụ → Thiết lập kho đầu tiên**. Trang đọc tiến độ từ cơ sở dữ liệu của tenant và mở các màn nghiệp vụ hiện có. Quyền, hạn mức kho và kiểm tra dữ liệu tiếp tục do các màn nghiệp vụ thực thi.

| Bước | Khi nào hiển thị đã xong |
| --- | --- |
| Tạo kho | Có ít nhất một kho đang hoạt động. Các bước theo kho dùng kho hoạt động có ID nhỏ nhất và hiển thị mã kho để Admin chọn đúng kho. |
| Tạo khu và ô kho | Kho đang thiết lập có ô nhận hàng và ô lưu hàng có thể soạn, cả hai thuộc khu đang hoạt động. |
| Thêm mã hàng | Danh mục tenant đã có ít nhất một SKU đang hoạt động. |
| Cấp quyền nhân viên, tùy chọn | Có USER đang hoạt động được gán vào kho đang thiết lập và có quyền trang hoặc chức năng kho. Admin tự vận hành có thể bỏ qua. |
| Tạo chứng từ đầu tiên | Có đơn nhập hoặc đơn bán thông thường còn hiệu lực, có ít nhất một dòng hàng tại kho đang thiết lập. Đây là mốc tạo chứng từ. |

Tiến độ cập nhật khi quay lại trang hoặc bấm **Cập nhật tiến độ**. Thuê bao chỉ đọc vẫn xem các bước và trạng thái. Khi kho đang thiết lập bị ngừng hoạt động, trang chuyển sang kho hoạt động kế tiếp và tính lại các bước theo kho.

## Nghiệm thu

- Tenant mới chỉ có Admin thấy các bước chưa hoàn tất. Tạo kho ở màn Kho làm hoàn tất bước đầu.
- Ô của kho khác, khu tắt và tài khoản nhân viên chưa gán quyền không tính vào tiến độ. Phiếu rỗng hoặc phiếu hủy không tính.
- Admin của tenant được xem tiến độ. Người dùng thường và tenant ngoài chế độ SaaS tiếp tục dùng ranh giới quyền của Tổng quan dịch vụ.
- Trang không tạo sẵn kho, tồn đầu kỳ, tài khoản hoặc chứng từ. Bộ bước có thể dùng tiếp với dữ liệu đã có.
