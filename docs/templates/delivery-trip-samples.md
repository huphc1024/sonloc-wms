# Mẫu chứng từ và bảng giá chuyến giao

Bộ mẫu dùng dữ liệu giả để đối chiếu một chuyến từ đơn xuất kho đến chốt cước. Mở các CSV ở chế độ UTF‑8. Dùng POD và bảng giá để đối chiếu bên ngoài, sau đó nhập số kiện, mã chứng từ và số cước trong Admin. CSV chốt cước có cùng cột với tệp xuất từ Admin.

| Mẫu | Cách dùng |
| --- | --- |
| [Phiếu xác nhận giao hàng để in A4](../../admin/src/pages/deliveryTrips/pod-form.html) | Trong chi tiết chuyến, bấm **In phiếu POD** ở đơn bán để chuẩn bị lượt kế tiếp hoặc ở từng dòng lịch sử để in lại lượt đã ghi. Khi giao được hàng, người nhận ký trên phiếu và điều phối nhập mã phiếu vào Admin. Khi giao 0 kiện, ghi lý do và để trống phần ký của người nhận nếu họ vắng mặt. |
| [Bảng kê chứng từ giao (POD)](delivery-trip-pod.csv) | Một dòng cho mỗi lượt giao của một SO. Giữ mã chuyến, kho, số SO, số kiện giao trong lượt và tham chiếu chứng từ đã lưu. `planned_packages` là tổng dự kiến của SO và lặp lại để tra cứu. Cộng `delivered_packages` để đối chiếu. Khi giao ít hơn số còn lại, ghi lý do. Khi có kiện giao thành công, nhập mã POD vào Admin. |
| [Bảng giá theo tuyến](delivery-trip-rate-card.csv) | Dùng mã chủ hàng, nhà vận tải, kho và tuyến để tìm giá. Mẫu chọn giá theo ngày xuất giao ở giờ Việt Nam và tính cả ngày hết hiệu lực. Mỗi loại phí có đơn vị tính và hai số tiền VND nguyên riêng cho thu chủ hàng và trả nhà vận tải. Đối chiếu điều kiện áp phí trước khi cộng vào số chốt. |
| [Bảng kê chốt cước](delivery-trip-settlement.csv) | Một dòng mỗi chuyến đã chốt. Nối về chứng từ bằng mã chuyến và mã kho trong cùng tenant. Ghi lý do kèm tham chiếu duyệt khi số cuối khác số khai báo. |

## Đối chiếu mẫu

1. Chuyến `DT-DEMO-01` giao cho `SO-DEMO-01` tổng 10 kiện, gồm 8 kiện ở lượt đầu và 2 kiện ở lượt giao bù. Kho lưu hai chứng từ theo hai mã POD. Chỉ chốt cước sau khi đủ cả 10 kiện.
2. Giá cơ bản tính trên 10 kiện giao được. Cước khai báo thu chủ hàng là 10 × 12.000 = **120.000 VND**, cước trả nhà vận tải là 10 × 8.000 = **80.000 VND**.
3. Phụ phí giao bù được duyệt một lần cho cả chuyến, cộng **5.000 VND** vào cước thu và **2.000 VND** vào cước trả. Số chốt tương ứng là **125.000 VND** và **82.000 VND**. Người có quyền Billing nhập hai số cuối cùng lý do chênh lệch.

Khi có mẫu khách hàng, đối chiếu mã SO/POD, đơn vị tính phí, ngày chọn giá, điều kiện phụ phí và cách thể hiện thuế trước khi dùng bảng thật. Admin lưu tham chiếu POD và số cước đã nhập. Việc lưu bản chứng từ và tính cước theo bảng mẫu thực hiện bên ngoài Admin.
