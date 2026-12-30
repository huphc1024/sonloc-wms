# Tài liệu chức năng và use case TP Flow

Bộ tài liệu tiếng Việt dành cho nghiệp vụ, triển khai, đào tạo và kiểm thử. Bản cập nhật bao gồm các luồng sau migration 109–117, gồm yêu cầu đơn Portal, GPS chuyến giao, chấm công, định giá thuê, chênh lệch RMA và chốt kỳ lương. Tài liệu bàn giao máy nằm trong thư mục `handover`. Tài liệu [bàn giao pilot](../tp-flow-pilot-handover.md) cung cấp bối cảnh Alpha/Beta và điều kiện phát hành.

| Tài liệu | Nội dung |
| --- | --- |
| [01. Danh mục chức năng](01-danh-muc.md) | Màn hình, tác nhân, thao tác, quyền và điều kiện kích hoạt. |
| [02. Use case vận hành kho](02-use-case-kho.md) | Nhập, cất, xuất, trả, kiểm kê, điều chỉnh, chuyển kho và quản lý vị trí. |
| [03. Use case giao hàng, 3PL và quản trị](03-use-case-dich-vu.md) | Chuyến giao, cước, chấm công, khách hàng, tích hợp, AI, SaaS và bảo trì. |
| [04. Bộ sơ đồ](04-so-do.md) | Ngữ cảnh, use case, thành phần, hoạt động, trình tự, trạng thái và ERD. |
| [05. Ma trận nghiệm thu](05-nghiem-thu.md) | Tiền điều kiện, ca chính, ca lỗi, kết quả quan sát và thứ tự chạy demo. |
| [06. Chức năng bổ sung](06-chuc-nang-bo-sung.md) | Yêu cầu xuất, báo cáo, điều vận và GPS, thuê, công theo giờ, chênh lệch hàng trả và chuyển kho. |

## Phạm vi sử dụng

- **Admin web** phục vụ quản trị và điều hành. **Mobile Expo** phục vụ thao tác tại kho. **Cổng khách hàng** cung cấp dữ liệu tra cứu theo chủ hàng. API tích hợp phục vụ hệ thống bên ngoài. Console SaaS có thể chạy riêng để vận hành nhiều doanh nghiệp.
- Danh mục mô tả tính năng hiện diện trong mã nguồn. Môi trường Windows demo đã xác nhận đăng nhập Admin và kết nối database `sentry`. Portal, mobile, worker, SaaS operator, nhà cung cấp thanh toán và dịch vụ bản đồ cần môi trường tương ứng để nghiệm thu.
- Sơ đồ dùng Mermaid và có thể xem khi mở Markdown trên GitHub. Các mã `UC-xx` nối danh mục với đặc tả, sơ đồ và ma trận nghiệm thu.

## Thuật ngữ

| Thuật ngữ | Cách dùng |
| --- | --- |
| PO, SO, TO | Đơn mua/nhập, đơn bán/xuất, lệnh chuyển kho. |
| SKU, lot, HSD | Mã hàng, lô, hạn sử dụng. |
| Bin, staging, zone | Vị trí lưu, vị trí chờ xử lý, khu trong kho. |
| FEFO, wave pick | Ưu tiên xuất lô hết hạn sớm, gom tác vụ lấy hàng của nhiều đơn. |
| RMA, backorder | Chứng từ hàng trả, phần hàng thiếu chờ xử lý/giao sau. |
| 3PL, POD, DLQ | Dịch vụ logistics cho chủ hàng, chứng từ giao hàng, hàng đợi bản tin giao lỗi cần xử lý. |
| Tenant | Môi trường nghiệp vụ của một doanh nghiệp. Một tenant có thể phục vụ nhiều chủ hàng. |
