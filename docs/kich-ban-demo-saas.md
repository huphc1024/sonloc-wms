# Kịch bản demo TP Flow SaaS

**Thời lượng 12–15 phút.** Theo chân chủ hàng từ xuất kho đến giao đủ, chốt cước và đối soát. Kết thúc bằng cách operator kiểm tra tenant và bản sao đã xác minh.

## Chuẩn bị

- Dùng hai tenant giả Alpha/Beta. Alpha có gói Kho + Vận tải và bật chuyến giao. Chuẩn bị phiên Admin Alpha, phiên Portal Alpha và phiên operator riêng để chuyển màn hình nhanh.
- Trên Alpha, tạo kho `WH-01`, chủ hàng `CUST-DEMO`, SKU thuộc khách và SO `SO-DEMO-01` đã xuất. Chuẩn bị thêm một phiếu chuyển kho hoặc RMA đang chờ nếu muốn chiếu phần mở rộng.
- Tạo một chuyến xuất giao cho SO trên, dự kiến **10 kiện**, với nhà vận tải trùng bảng giá. Khai báo `RATE-DEMO-01`, tuyến `ROUTE-DEMO`, đơn giá thu/trả **12.000/8.000 đ mỗi kiện**, phụ phí giao bù **5.000/2.000 đ mỗi chuyến**. Đặt tỷ lệ chiết khấu cước thu **10%**.
- Có sẵn tài khoản điều phối và tài khoản Billing. Chuẩn bị một bản sao đã xác minh và bằng chứng khôi phục để trình chiếu mà không phải chờ lịch chạy.

## Trình tự

| Phút | Thao tác | Lời dẫn và điểm cần thấy |
| --- | --- | --- |
| 0–2 | Mở Tổng quan dịch vụ của Alpha, rồi chuyển sang Portal Alpha. | “Mỗi doanh nghiệp thấy đúng môi trường, gói và kho của mình.” Chỉ ra gói Kho + Vận tải và đơn `SO-DEMO-01` đã xuất. |
| 2–5 | Mở chuyến giao. In POD, ghi lần đầu **8 kiện** với `POD-DEMO-08` và lý do còn 2 kiện. Ghi lần hai **2 kiện** với `POD-DEMO-02`. | “Một chuyến có thể giao nhiều lượt. Mỗi lượt có chứng từ riêng.” Sau lượt đầu chuyến còn thiếu 2 kiện. Sau lượt hai chuyến đủ 10 kiện và cho phép Billing chốt. |
| 5–8 | Trong vai Billing, chọn `ROUTE-DEMO`, xác nhận phụ phí giao bù rồi chốt. Xuất CSV. | “Hệ thống tính riêng tiền thu chủ hàng và tiền trả nhà vận tải.” Cước cơ bản thu/trả **120.000/80.000 đ**. Sau phụ phí là **125.000/82.000 đ**. Chiết khấu **12.500 đ**, thực thu **112.500 đ**, thực trả **82.000 đ**. CSV có mã giá và tuyến. |
| 8–11 | Sang console operator, mở **Môi trường doanh nghiệp** và chọn Alpha. | Chỉ ra mốc kiểm tra mới nhất, gói và hạn mức đang chạy, mốc sao lưu và mã hồ sơ. Mở bằng chứng phục hồi để cho thấy bản sao đã được đối chiếu trên DB riêng. |
| 11–12 | Chuyển sang Beta hoặc dùng một tab đã đăng nhập Beta để đối chiếu. | “Beta có dữ liệu và gói riêng.” Xác nhận Beta chỉ hiện môi trường và dữ liệu của Beta. |
| 12–15 | Nếu còn thời gian, trình chiếu chuyển kho nhận từng đợt hoặc RMA nhận hàng hỗn hợp. | Với RMA, dùng 3 đơn vị gồm 2 đạt vào Staging và 1 cách ly. Với chuyển kho, ghi nhận từng đợt và chỉ ra điều kiện đóng phiếu. |

## Chốt buổi demo

- Cho người xem đối chiếu **hai POD, bảng chốt cước và CSV**.
- Nêu mốc vận hành của bản thử. Giám sát mỗi 15 phút, sao lưu 02:00 và 14:00 giờ Việt Nam, RPO 24 giờ và RTO 4 giờ là mục tiêu.
- Nếu cần chạy lại luồng giao nhận trực tiếp, chuẩn bị SO và chuyến mới để có thể chốt một lần. Có thể dùng bộ mẫu trong [chứng từ và bảng giá chuyến giao](templates/delivery-trip-samples.md).

Buổi demo dùng dữ liệu và hostname thử. Nghiệm thu production cần host, dữ liệu, lịch vận hành và phạm vi phát hành được xác nhận riêng.
