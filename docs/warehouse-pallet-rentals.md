# Cho thuê kho và pallet

## Phạm vi bản đầu

- Vào **Thanh toán → Cho thuê kho & pallet**. Chọn kho và hợp đồng khách hàng đang hiệu lực, dùng VND. Người có quyền Billing chỉ thao tác trên kho được gán.
- **Thuê kho:** chọn nguyên kho hoặc một khu trong kho. Dùng giá cố định mỗi ngày hoặc m² × đơn giá mỗi m² mỗi ngày. Một khu đang được giữ chỗ không thể cho thuê chồng ngày. Thuê nguyên kho giữ toàn bộ các khu trong khoảng đó. Bản đầu quản lý theo kho và khu.
- **Thuê pallet:** chọn mã pallet vật lý đang có trong hệ thống để ghi nhận bàn giao theo hợp đồng. Mỗi bản thuê giữ một mã pallet và dùng đơn giá pallet/ngày. Ghi ngày trả để dừng phí và giải phóng lịch thuê. Giữ chỗ và bàn giao cho thuê là nghiệp vụ thương mại. Tồn kho, vị trí và xuất hàng tiếp tục do các luồng kho hiện có quản lý.
- Giá và diện tích được lưu trên lần thuê. Ngày tính theo lịch Việt Nam. Tính phí từ ngày bắt đầu, bỏ ngày kết thúc hoặc ngày trả, tùy mốc nào đến trước. Chốt phí đến hết một ngày đã kết thúc. Lượt chốt lặp chỉ bổ sung ngày chưa ghi.
- Có thể hủy lượt đặt trước ngày bắt đầu để giải phóng lịch giữ chỗ. Lượt hủy không phát sinh phí.
- Khoản thuê đi vào bảng kê của đúng hợp đồng để lập hóa đơn. Hợp đồng phải bao phủ kỳ thuê. Hợp đồng có hạn phải ghi ngày kết thúc thuê trong phạm vi hiệu lực. Hợp đồng đã có khoản thuê tiếp tục dùng VND.
- Khi hợp đồng thuê kho đã bao gồm phí lưu pallet, bật tùy chọn trên lần thuê. Lần thuê này bắt đầu sớm nhất ngày mai để tránh trùng với phí lưu đã chạy hôm nay. Khoản phí lưu pallet theo ngày của cùng khách được bỏ trong kho hoặc khu đã bao gồm. Thuê pallet vật lý có thể được thu riêng nếu hợp đồng có dòng này. Phí đã ghi nhận cần đối soát trước khi điều chỉnh lại ngày.
- Với ngày quá khứ có hợp đồng bao phí lưu, job lưu kho yêu cầu đối soát theo chứng từ ngày đó vì vị trí pallet có thể đã đổi. Phí thuê kho và thuê pallet vẫn chốt được cho các ngày đã qua từ lịch thuê.

## Ca nghiệm thu

| Tình huống | Kết quả |
| --- | --- |
| Thuê khu 50 m² × 20.000 đ/m²/ngày, trong hai ngày | 2.000.000 đ tiền thuê. |
| Thuê một pallet × 10.000 đ/ngày trong ba ngày rồi trả | 30.000 đ. Ngày trả có thể giao cho hợp đồng khác. |
| Đặt nguyên kho cùng kỳ với một khu đã đặt | Từ chối. Hai khu khác nhau có thể lập hai lần thuê. |
| Thuê pallet trùng ngày hoặc ghi phí hai lần | Chặn lịch trùng. Lượt chốt lại không tạo thêm dòng đã có. |
| Thuê khu đã bao gồm lưu pallet | Tính phí thuê khu. Không cộng phí lưu pallet của cùng khách và khu trong ngày được bao phủ. |
| Hai hợp đồng cùng khách | Hóa đơn chỉ lấy các dòng thuê của đúng hợp đồng. |

## Biểu giá và giao dịch bổ sung

- **Giá tháng dương lịch.** Lập phí theo số ngày sử dụng trong tháng, chia theo số ngày thực tế của tháng đó. Thuê trọn tháng cho ra đúng đơn giá tháng, kể cả khi chốt phí nhiều lần.
- **Giá theo bậc ngày thuê.** Mỗi bậc có ngày bắt đầu và đơn giá. Đơn giá mới áp dụng từ mốc đó về sau trong kỳ thuê. Ví dụ, 10.000 đ/ngày và bậc 8.000 đ từ ngày thứ ba cho tổng 36.000 đ trong bốn ngày.
- **Tiền cọc.** Ghi mức đã thỏa thuận khi tạo lần thuê, rồi ghi nhận thu hoặc hoàn theo chứng từ. Thu và hoàn cọc theo dõi trong sổ giao dịch. Số đang giữ không vượt mức thỏa thuận.
- **Hư hỏng hoặc mất.** Kế toán ghi số tiền và lý do hoặc số chứng từ. Khoản bồi thường vào bảng kê của đúng hợp đồng, tiền cọc đang giữ được theo dõi riêng. Cần migration 113.
