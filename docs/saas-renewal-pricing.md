# Tính phí thuê bao theo doanh nghiệp

Người có quyền vận hành SaaS mở **Thuê bao → Thanh toán gia hạn** và chọn một cách tính cho doanh nghiệp. Gói dịch vụ tiếp tục quyết định tính năng và hạn mức kho.

| Cách tính | Cấu hình | Khi tạo yêu cầu thanh toán |
| --- | --- | --- |
| Giá cố định | Nhập số tiền VND mỗi kỳ gia hạn. | Dùng mức tiền đã lưu làm phí trước chiết khấu. |
| Theo doanh thu | Nhập tỷ lệ đến hai số thập phân. | Chọn tháng đã kết thúc và bấm **Lấy doanh thu từ doanh nghiệp**. Có thể nhập số đã đối soát và mã báo cáo khi dữ liệu WMS chưa đủ. Hệ thống nhân doanh thu với tỷ lệ, làm tròn nửa lên đến đồng. |

Doanh thu tự lấy theo tháng lịch giờ Việt Nam. Đơn bán đã xuất dùng giá trị hàng hóa VND đã lưu trừ chiết khấu, kể cả khi đơn về sau đã hoàn tiền. Chứng từ hoàn tiền có giá trị hàng hóa VND âm được trừ trong tháng ghi nhận hoàn. Đơn hủy, đơn chưa xuất, chứng từ RMA kho, giao bù và dòng vận chuyển nằm ngoài số tính phí. Kỳ có chứng từ chưa lưu giá trị hàng hóa VND, gồm các chứng từ POS cũ chỉ có tổng tiền, cần đối soát thủ công. Không chuyển đổi ngoại tệ hoặc suy ra VAT và cước từ tổng thanh toán.

Khi dùng báo cáo bên ngoài, operator nhập doanh thu thuần đã đối soát theo hợp đồng và mã tham chiếu, ví dụ `2027-01 / SALES-001`. Với số lấy tự động, hệ thống đọc lại trước khi tạo link. Nếu số thay đổi, tải lại báo cáo và kiểm tra. Link lưu kỳ và căn cứ tính phí. Kỳ đã thu hoặc đang chờ đối soát chỉ được tính tự động một lần.

Ví dụ doanh thu **280.000.000 đ** và tỷ lệ **1%** cho phí gốc **2.800.000 đ**. Với chiết khấu thuê bao **10%**, số thu là **2.520.000 đ**. Cấu hình giá cố định không yêu cầu nhập doanh thu. Phí sau chiết khấu phải lớn hơn 0 khi tạo link payOS.

Thay đổi chính sách dùng cho yêu cầu mới. Yêu cầu đã ghi nhận giữ số tiền, tỷ lệ và căn cứ để đối soát hoặc thử lại. Doanh nghiệp chưa cấu hình tiếp tục dùng luồng nhập phí thủ công. Màn cấu hình hoạt động khi PayOS tắt. Khi triển khai, sao lưu SQLite của operator theo quy trình hiện có trước khi nâng bản API. API cập nhật schema SQLite khi khởi động.

## Kết nối doanh thu

Cấu hình `WMS_SAAS_TENANT_ROOT` trên API operator trỏ đến thư mục cấp tenant riêng đã được cấp quyền đọc. Chỉ các tenant đã bàn giao và có cổng API đăng ký mới được tra cứu. Tenant cấp mới có khóa `WMS_TENANT_BILLING_TOKEN` trong cấu hình riêng. Tenant hiện có cần cấp một khóa URL-safe ngẫu nhiên riêng, dài 32–128 ký tự, khác khóa giám sát, rồi khởi động lại API. Đường lấy doanh thu dùng cổng loopback đã đăng ký trên cùng máy và chỉ trả số tổng theo tháng.

[Quy tắc chiết khấu](saas-discounts.md)
