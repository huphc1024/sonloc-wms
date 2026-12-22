# Mẫu chứng từ và bảng giá chuyến giao

Bộ mẫu dùng dữ liệu giả để đối chiếu một chuyến từ đơn xuất kho đến chốt cước. Mở các CSV ở chế độ UTF‑8. Nhập số kiện và mã POD trong Admin. Billing chọn bảng giá để tính cước hoặc nhập thủ công. CSV chốt cước có cùng cột với tệp xuất từ Admin.

| Mẫu | Cách dùng |
| --- | --- |
| [Phiếu xác nhận giao hàng để in A4](../../admin/src/pages/deliveryTrips/pod-form.html) | Trong chi tiết chuyến, bấm **In phiếu POD** ở đơn bán để chuẩn bị lượt kế tiếp hoặc ở từng dòng lịch sử để in lại lượt đã ghi. Khi giao được hàng, người nhận ký trên phiếu và điều phối nhập mã phiếu vào Admin. Khi giao 0 kiện, ghi lý do và để trống phần ký của người nhận nếu họ vắng mặt. |
| [Bảng kê chứng từ giao (POD)](delivery-trip-pod.csv) | Một dòng cho mỗi lượt giao của một SO. Giữ mã chuyến, kho, số SO, số kiện giao trong lượt và tham chiếu chứng từ đã lưu. `planned_packages` là tổng dự kiến của SO và lặp lại để tra cứu. Cộng `delivered_packages` để đối chiếu. Khi giao ít hơn số còn lại, ghi lý do. Khi có kiện giao thành công, nhập mã POD vào Admin. |
| [Bảng giá theo tuyến](delivery-trip-rate-card.csv) | Nhập hai dòng của mẫu vào cùng một phiên bản trong **Chuyến giao hàng → Bảng giá khách hàng**. Dòng `BASE` là đơn giá kiện, dòng `EXTRA_DELIVERY` là phụ phí giao bù mỗi chuyến. |
| [Bảng kê chốt cước](delivery-trip-settlement.csv) | Một dòng mỗi chuyến đã chốt. Nối về chứng từ bằng mã chuyến và mã kho trong cùng tenant. Ghi lý do kèm tham chiếu duyệt khi số cuối khác số khai báo. |

## Đối chiếu mẫu

1. Chuyến `DT-DEMO-01` giao cho `SO-DEMO-01` tổng 10 kiện, gồm 8 kiện ở lượt đầu và 2 kiện ở lượt giao bù. Kho lưu hai chứng từ theo hai mã POD. Chỉ chốt cước sau khi đủ cả 10 kiện.
2. Giá cơ bản tính trên 10 kiện giao được. Cước khai báo thu chủ hàng là 10 × 12.000 = **120.000 VND**, cước trả nhà vận tải là 10 × 8.000 = **80.000 VND**.
3. Billing xác nhận phụ phí giao bù một lần cho cả chuyến, cộng **5.000 VND** vào cước thu và **2.000 VND** vào cước trả. Giá đề xuất tương ứng là **125.000 VND** và **82.000 VND**. Với chiết khấu 10%, số chốt là **112.500 VND** thu và **82.000 VND** trả.

## Cách áp dụng bảng giá

1. Người có quyền chuyến giao và Billing thêm phiên bản giá cho kho được phân quyền. Nhập đúng mã khách hàng lưu trên đơn bán, tên nhà vận tải, mã tuyến, ngày hiệu lực và giá thu/trả nguyên VND. Tên nhà vận tải khớp không phân biệt chữ hoa/thường. Mã khách hàng phải trùng chính xác.
2. Admin chụp mã khách hàng khi tạo chuyến. Khi giao đủ, bảng giá ứng với kho, nhà vận tải, mã khách chung của các đơn và ngày xuất giao theo giờ Việt Nam sẽ hiện trong chốt cước. Billing chọn tuyến thực tế. Trong cùng tuyến, hệ thống dùng bản có ngày bắt đầu gần ngày xuất giao nhất. Ngày kết thúc có tính cả ngày đó. Khi phiên bản gần nhất đã hết hạn, nhập tay hoặc thêm phiên bản mới cho thời gian phù hợp.
3. Cước cơ bản bằng số kiện giao thành công nhân đơn giá. Chỉ hiện lựa chọn phụ phí nếu một đơn có lượt giao thành công kèm POD sau lượt đầu. Phụ phí được xác nhận và cộng một lần mỗi chuyến. Nếu chốt khác giá đề xuất, nhập lý do. Chiết khấu áp lên tổng cước thu sau phụ phí.
4. Chốt cước lưu bản giá, định lượng và số tiền đã sử dụng. CSV thêm mã bảng giá và tuyến. Các chuyến cũ, chuyến thiếu mã khách hoặc gom nhiều khách vẫn dùng chốt cước thủ công.

Áp migration `104` trước khi chạy API mới trên cơ sở dữ liệu đang dùng. Mẫu thật cần đối chiếu mã khách, POD, đơn vị tính phí và điều kiện phụ phí. Giá hiện tính theo kiện và phụ phí giao bù bằng VND. Thuế và cách tính theo quãng đường hoặc khối lượng nằm ngoài bộ giá này.
