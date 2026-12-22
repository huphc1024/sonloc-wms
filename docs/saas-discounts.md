# Chiết khấu thuê bao và cước chuyến giao

| Khoản | Chính sách mặc định | Ghi đè theo giao dịch |
| --- | --- | --- |
| Phí thuê bao | Operator chọn tenant tại **Thuê bao → Thanh toán gia hạn**, nhập tỷ lệ mặc định và lưu chính sách. Có thể cấu hình khi payOS tắt. | Nhập **Chiết khấu lần này** khi tạo link. |
| Cước thu chủ hàng | Người có quyền **Cài đặt** chỉnh tỷ lệ cước thu mặc định trong **Cài đặt → Quy trình hoàn tất đơn**. Chính sách nằm trong DB của tenant. | Người có quyền Billing nhập **Chiết khấu lần này** khi chốt chuyến. Cước trả nhà vận tải giữ nguyên. |

Để trống tỷ lệ giao dịch để dùng chính sách. Nhập **0%** để bỏ chiết khấu lần đó. Tỷ lệ hỗ trợ từ 0% đến 100%, tối đa hai số lẻ. Thiết lập mặc định ban đầu là 0%.

**Cách tính.** Tiền giảm = số tiền trước chiết khấu × tỷ lệ, làm tròn nửa lên đến đồng. Số cuối = số tiền trước chiết khấu − tiền giảm. Ví dụ 101.000 VND × 12,5% = 12.625 VND, còn 88.375 VND. Thuê bao cần số tiền sau giảm lớn hơn 0 để tạo link payOS. Giao dịch 0 VND dùng quy trình gia hạn thủ công.

Mỗi link đã tạo và mỗi chuyến đã chốt giữ nguyên số gốc, tỷ lệ và số giảm tại thời điểm ghi nhận. Thay đổi chính sách áp dụng cho giao dịch mới. CSV chuyến đã chốt có thêm ba cột ở cuối để đối soát. Quy tắc chiết khấu trên đơn bán tiếp tục áp riêng theo khách hoặc nhóm khách.

Áp migration `103_freight_discounts.sql` trước khi triển khai API chuyến giao. SQLite operator thêm bảng chính sách và cột lịch sử giao dịch khi khởi động. Client gia hạn cũ gửi payload không có `discount_bps` giữ nghĩa số tiền đã chốt. Client mới gửi tỷ lệ cụ thể để ghi đè hoặc `null` để dùng mặc định phía máy chủ.
