# Chức năng bổ sung và nghiệm thu

Các luồng dưới đây dùng schema sau migration 109–115. Ảnh trong phụ lục cung cấp dữ liệu minh họa để chỉ rõ thao tác và trạng thái cần kiểm.

## UC-40 — Yêu cầu xuất hàng qua cổng khách

**Tác nhân.** Chủ hàng có quyền Đơn xuất, nhân viên có quyền Đơn bán và phạm vi kho tương ứng.

1. Vào **Đơn xuất → Yêu cầu xuất hàng**. Chọn kho đã liên kết, điền địa chỉ, SKU, số lượng và ghi chú.
2. Gửi duyệt và theo dõi trạng thái trong danh sách. Kho và SKU được xác thực theo chủ hàng.
3. Ở Admin, vào **Đơn bán → Duyệt yêu cầu xuất hàng của khách**. Duyệt để tạo SO theo luồng kho hiện hành hoặc từ chối kèm lý do. Khách xem kết quả và mở SO từ liên kết khi đã duyệt.

**Nghiệm thu.** Gửi lại cùng mã yêu cầu và cùng dữ liệu chỉ sinh một yêu cầu. Nhân viên sai kho và khách khác không thấy yêu cầu. Duyệt lặp không sinh thêm SO.

~~~mermaid
sequenceDiagram
    actor C as Chủ hàng
    participant P as Cổng khách hàng
    actor W as Nhân viên kho
    participant S as Đơn bán
    C->>P: Gửi kho, địa chỉ, SKU và số lượng
    P-->>C: Chờ duyệt
    W->>P: Mở yêu cầu thuộc kho
    alt Duyệt
        W->>S: Tạo SO từ yêu cầu
        S-->>P: Mã đơn và trạng thái đã duyệt
    else Từ chối
        W->>P: Ghi lý do
    end
    P-->>C: Hiển thị kết quả
~~~

## UC-41 — Báo cáo cho chủ hàng

**Tác nhân.** Người có quyền Báo cáo trên cổng khách hàng.

1. Mở **Báo cáo**, chọn **Nhập xuất hàng** hoặc **Tuổi tồn kho**.
2. Đối chiếu phiếu nhận, hàng trả hoặc lượng xuất theo SKU, kho và chứng từ. Tuổi tồn dựa vào ngày nhận sớm nhất đã ghi nhận cho pallet và SKU. Hàng thiếu phiếu nhận phù hợp hiện **Chưa rõ**.

**Nghiệm thu.** So dữ liệu của hai tài khoản khác khách. Báo cáo chỉ trả hàng của khách hiện tại và kiểm quyền kể cả khi mở URL trực tiếp. Thử hàng có tuổi tồn xác định và hàng chưa rõ.

~~~mermaid
flowchart TD
    A["Chủ hàng mở Báo cáo"] --> B{"Có quyền reports?"}
    B -->|Có| C{"Chọn báo cáo"}
    B -->|Không| D["Từ chối truy cập"]
    C --> E["Phiếu nhận, hàng trả và lượng đã xuất"]
    C --> F["Tồn theo SKU, kho, lô và tuổi"]
    E --> G["Chỉ trả dữ liệu của chủ hàng"]
    F --> G
~~~

## UC-42 — Sắp tuyến và chia sẻ vị trí giao hàng

**Tác nhân.** Điều phối có quyền chuyến giao và tài xế được gán.

1. Trong **Tạo chuyến**, thêm đơn, đặt tọa độ kho và điểm giao. Dùng **Gợi ý thứ tự giao nhanh hơn** khi đủ điểm và có Google Routes. Rà thứ tự, ràng buộc giờ giao rồi lưu.
2. Trong chuyến nháp, dùng nút lên xuống và **Lưu thứ tự giao hàng**. Gán tài xế trước khi xuất phát.
3. Sau xuất phát, tài xế mở **Vị trí tài xế** trên cổng nhân viên web, cấp quyền vị trí và bấm chia sẻ. Điều phối xem vị trí gần nhất trong chi tiết chuyến.
4. Tài xế dừng chia sẻ hoặc rời màn hình. Vị trí quá hai phút không hiển thị. Chuyến giao xong xóa vị trí đã lưu.

**Nghiệm thu.** Kho xuất đứng đầu, hai người sửa thứ tự đồng thời báo xung đột, tài xế khác không gửi được vị trí. Dùng HTTPS và thiết bị thật để xác nhận GPS. Tính tuyến cần Google Routes API.

~~~mermaid
flowchart LR
    A["Lập chuyến và đặt điểm"] --> B["Gợi ý thứ tự qua Google Routes"]
    A --> C["Sắp thứ tự thủ công"]
    B --> D["Chuyến nháp"]
    C --> D
    D --> E["Gán tài xế và xuất phát"]
    E --> F["Tài xế bật chia sẻ"]
    F --> G["Điều vận xem vị trí gần nhất"]
    G --> H["Dừng chia sẻ hoặc hoàn tất chuyến"]
~~~

## UC-43 — Tính phí thuê, cọc và bồi thường

**Tác nhân.** Kế toán 3PL có quyền Billing tại kho.

1. Mở **Thuê kho và pallet**, chọn tài sản, kho, hợp đồng và kỳ thuê. Chọn giá theo ngày, giá tháng hoặc giá theo bậc ngày thuê. Nhập mức cọc nếu có.
2. Ghi thu hoặc hoàn cọc cùng chứng từ. Số tiền giữ không vượt mức đã thỏa thuận. Ghi khoản hư mất riêng để đưa vào bảng kê đúng hợp đồng.
3. Chốt phí đến ngày đã kết thúc. Thuê theo tháng phân bổ theo số ngày thực tế của tháng. Giá bậc áp dụng từ ngày thuê đã đặt và không tính lại các ngày trước đó.

**Nghiệm thu.** Giá 10.000 đ, từ ngày thứ ba còn 8.000 đ, bốn ngày cho tổng 36.000 đ. Chốt nhiều đợt của tháng thuê trọn vẫn bằng đơn giá tháng. Thử gửi lại giao dịch cọc và kiểm hóa đơn chỉ nhận các phí của hợp đồng đang lập.

~~~mermaid
flowchart TD
    A["Hợp đồng và lịch thuê"] --> B["Biểu giá ngày, tháng hoặc theo bậc"]
    A --> C["Sổ thu và hoàn cọc"]
    A --> D["Ghi bồi thường hư mất"]
    B --> E["Chốt từng ngày đã qua"]
    E --> F["Bảng kê đúng hợp đồng"]
    D --> F
    F --> G["Lập hóa đơn"]
~~~

## UC-44 — Giờ nghỉ và tiền công tạm tính

**Tác nhân.** Nhân viên có quyền Chấm công và ADMIN thiết lập đơn giá.

1. Quét QR để vào ca. Vào **Chấm công của tôi** để bắt đầu và kết thúc nghỉ. Khi ra ca, khoảng nghỉ đang mở kết thúc theo mốc ra.
2. Trong **Chấm công → Tạm tính tiền công**, ADMIN chọn kho, nhân viên, ngày hiệu lực, đơn giá giờ và hệ số tăng ca. Hệ số mặc định là 1,5 và có thể sửa.
3. Phút làm đến thời lượng ca đã lập được tính đơn giá thường; phần vượt thời lượng ca được nhân hệ số tăng ca. ADMIN có thể nhập khoản phụ cấp hoặc khấu trừ kèm ngày áp dụng, số tiền và diễn giải.
4. Chọn khoảng ngày và xuất CSV. Báo cáo cộng khoản điều chỉnh trong khoảng đã chọn, đánh dấu ca đang mở và thời lượng thiếu đơn giá. Đây là tiền công tạm tính; không tự phân loại ca đêm, ngày nghỉ hoặc ngày lễ.
5. Khi dữ liệu đã đủ, ADMIN chốt khoảng ngày đang chọn. Hệ thống lưu ảnh chụp bảng lương cùng người chốt, thời điểm và tổng kỳ. Sau đó dữ liệu công, đơn giá và điều chỉnh của ngày đã khóa không thể thay đổi; CSV chuyển sang bản lương chính thức. Chỉ cho chốt khi không còn ca mở, mọi phút công có đơn giá và tổng của từng nhân viên không âm.

**Nghiệm thu.** Ca 8 giờ, nghỉ 30 phút và đơn giá 40.000 đ/giờ cho 300.000 đ. Ca có 9 giờ làm ròng, hệ số 1,5 cho 380.000 đ. Thêm phụ cấp 50.000 đ và khấu trừ 10.000 đ thì tạm tính 420.000 đ. Chốt kỳ thành công và đối chiếu ảnh chụp, người chốt, thời điểm và CSV chính thức. Thử chốt khi còn ca mở, thiếu đơn giá, tổng âm, sửa công hoặc đơn giá sau chốt, và kỳ bị chồng lấn.

~~~mermaid
flowchart LR
    A["Quét QR vào ca"] --> B["Ghi các khoảng nghỉ"]
    B --> C["Quét QR ra ca"]
    C --> D["Số phút làm sau giờ nghỉ"]
    E["Đơn giá theo ngày hiệu lực"] --> F["Tạm tính tiền công"]
    D --> F
    F --> G["Bảng và CSV"]
~~~

## UC-45 — Duyệt chênh lệch hàng trả và chuyển kho

**Tác nhân.** Nhân viên nhận hàng và người quản lý có quyền duyệt ngoại lệ tại kho.

1. Nhận hàng tốt vào vị trí chờ xử lý, cách ly hàng hỏng. Với RMA vào **Chênh lệch hàng trả** để ghi loại, số lượng và ghi chú. Với chuyển kho ghi số lượng thực nhận khi lập phiếu nhận.
2. Một người khác có quyền xử lý ngoại lệ rà chứng từ và ghi quyết định kèm lý do. RMA có các lựa chọn chốt thiếu, trả phần thừa, giữ cách ly hoặc bác ghi nhận. Chuyển kho có thể tiếp tục chờ hoặc ghi thiếu, giữ cách ly, chấp nhận hoặc từ chối hàng thừa.
3. Đối chiếu số còn nhận, quyết định và tồn. Hàng RMA thừa trả khách được xử lý ngoài tồn RMA. Chốt thiếu không cộng hàng vào tồn.

**Nghiệm thu.** Mở phiếu có ba đơn vị, nhận hai và duyệt chốt một thiếu. Tồn chỉ tăng hai. Thử người ghi tự duyệt và người sai kho. Kiểm lượng hỏng vẫn ở vị trí cách ly và lịch sử có lý do xử lý.

~~~mermaid
flowchart TD
    A["Nhân viên ghi số nhận và chênh lệch"] --> B{"Loại chênh lệch"}
    B --> C["Thiếu"]
    B --> D["Thừa"]
    B --> E["Hỏng đã cách ly"]
    C --> F["Quản lý kho khác người ghi nhận duyệt"]
    D --> F
    E --> F
    F --> G["Ghi quyết định, lý do và đối soát tồn"]
~~~
