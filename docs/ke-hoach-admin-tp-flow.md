# Kế hoạch làm lại Admin TP Flow

Giữ Flask, PostgreSQL và React. Dùng bố cục danh sách bên trái, chi tiết và tác vụ bên phải đã duyệt ở demo đối soát chuyến. Dùng bộ màu Admin hiện tại gồm nền xám ấm, thanh điều hướng than và màu đồng cho thao tác chính.

| Thứ tự | Chủ trì | Bàn giao và điều kiện nghiệm thu |
| --- | --- | --- |
| 1. Giao diện và dữ liệu đang có | Frontend | Cập nhật demo theo màu cũ. Đưa bố cục danh sách–chi tiết vào màn Xe ra vào với API Flask hiện tại. Kiểm tra chuyển kho, lọc trạng thái, xem chi tiết, check-in và hoàn tất phiên cổng. |
| 2. Chốt nghiệp vụ chuyến và cước | BA + Tech Lead | Xác định nguồn mã chuyến, tuyến, nhà vận tải và cước khai báo. Chốt cách nối chuyến với phiên cổng, SO và bảng giá, điều kiện chốt, quyền điều chỉnh và liên hệ với hóa đơn. Dùng một kỳ đối soát mẫu để xác nhận quy tắc. |
| 3. Kết nối đối soát | Backend + Frontend | Bổ sung dữ liệu, API và màn hình đối soát theo hợp đồng đã chốt. Lưu phiên bản bảng giá, số tiền đã chốt và người thực hiện. Kiểm tra gửi lại hoặc hai người chốt cùng lúc chỉ tạo một kết quả. Nếu có migration DB, chạy thử trên bản sao pilot. |
| 4. Nghiệm thu pilot | Test Lead + PM | Chạy luồng hai doanh nghiệp trên dữ liệu thử. Kiểm tra phân quyền, cách ly, lịch sử đối soát, xuất CSV và liên hệ với hóa đơn. Chỉ đưa bản mới lên pilot sau khi các ca bắt buộc đạt. |

API `/admin/vehicle-movements` cung cấp phiên cổng, biển số, kho, PO/SO, thời điểm và trạng thái vận hành. Billing quản lý sự kiện phát sinh cước và hóa đơn. Nguồn dữ liệu tuyến, nhà vận tải và cước khai báo của từng chuyến cần được xác nhận trước khi kết nối nút **Chốt cước**.
