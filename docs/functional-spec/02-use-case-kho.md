# 02. Use case vận hành kho

[Mục lục](README.md) · [Danh mục](01-danh-muc.md) · [Sơ đồ](04-so-do.md) · [Nghiệm thu](05-nghiem-thu.md)

Các nghiệp vụ có ghi tồn phải thực hiện ở đúng kho. Kiểm tra song song chứng từ, tồn theo SKU/lô/bin và nhật ký khi thao tác có audit.

## UC-01 — Đăng nhập và đổi mật khẩu

**Tác nhân và điểm vào.** Nhân viên Admin/Mobile hoặc tài khoản Portal. Mỗi kênh có phiên và điểm vào tương ứng.

**Tiền điều kiện.** Tài khoản đang hoạt động và đã được cấp đúng ứng dụng.

**Luồng chính**

1. Nhập tên đăng nhập và mật khẩu.
2. Đổi mật khẩu nếu tài khoản được yêu cầu đổi ở lần đăng nhập.
3. Mở trang hoặc màn hình theo quyền. Đăng xuất khi kết thúc.

**Ngoại lệ và quy tắc.** Thông tin sai bị từ chối và có giới hạn thử lại. Quyền trang, mobile và chủ hàng được kiểm trong API.

**Kết quả.** Phiên đúng loại được tạo hoặc kết thúc. Màn hình bị giới hạn vẫn yêu cầu đúng quyền.

**Đối chiếu.** `api/routes/auth.py`, `api/routes/portal/portal_auth.py`.

## UC-02 — Theo dõi chỉ số vận hành

**Tác nhân và điểm vào.** Giám sát hoặc người được cấp Dashboard tại Admin.

**Tiền điều kiện.** Đã có dữ liệu trong khoảng thời gian và kho cần xem.

**Luồng chính**

1. Chọn kho hoặc kỳ xem theo bộ lọc có sẵn.
2. Mở Tổng quan, Bán hàng hoặc Năng suất.
3. Đối chiếu số liệu với màn hình nghiệp vụ và xử lý chênh lệch theo chứng từ.

**Ngoại lệ và quy tắc.** Kỳ trống có thể trả tập rỗng. Kết quả chịu phạm vi kho và quyền API.

**Kết quả.** Giám sát có số liệu tổng hợp để theo dõi hoạt động.

**Đối chiếu.** [Dashboard API](../dashboard-api.md), `admin/src/pages/Dashboard.jsx`.

## UC-03 — Cấu hình kho, khu, bin và vị trí ưu tiên

**Tác nhân và điểm vào.** Admin hoặc người có quyền, nhóm Dữ liệu.

**Tiền điều kiện.** Kho còn trong hạn mức nếu tenant giới hạn số kho. Mã và cấu trúc vị trí đã thống nhất.

**Luồng chính**

1. Tạo kho, khu và các bin trong kho.
2. Khai báo bin staging và bin lưu trữ phù hợp cấu hình nghiệp vụ.
3. Gán vị trí ưu tiên theo SKU/kho khi cần.
4. Kiểm tra ứng dụng nhận diện được vị trí trước khi nhập thật.

**Ngoại lệ và quy tắc.** Mã trùng hoặc liên kết sai bị chặn. Khi sửa/xóa phải kiểm tồn và liên kết nghiệp vụ đang sử dụng.

**Kết quả.** Hệ thống có cấu trúc vị trí dùng cho scan, gợi ý cất và bản đồ.

**Đối chiếu.** `admin_warehouse.py`, `admin_items.py`, [Thiết lập kho](../saas-warehouse-setup.md).

## UC-04 — Quản lý SKU, nhà cung cấp và import

**Tác nhân và điểm vào.** Admin hoặc người được cấp Items, Vendors, Imports.

**Tiền điều kiện.** Đã chuẩn hóa mã, barcode, đơn vị, thuộc tính theo dõi lô/HSD và chủ hàng khi cần.

**Luồng chính**

1. Tạo hoặc cập nhật SKU và nhà cung cấp.
2. Với danh sách lớn, chọn đúng loại import, dùng mẫu và chuẩn hóa liên kết tham chiếu.
3. Tải CSV, xem kết quả và kiểm vài dòng trên dữ liệu đích.

**Ngoại lệ và quy tắc.** Kiểm dòng sai định dạng, trùng mã hoặc thiếu tham chiếu qua kết quả import. Khi ngừng sử dụng SKU, xử lý theo trạng thái và ràng buộc dữ liệu.

**Kết quả.** Danh mục có thể được dùng khi lập PO/SO, quét mã và lọc dữ liệu theo chủ hàng.

**Đối chiếu.** [Admin Panel](../admin-panel.md), `admin_items.py`, `admin_vendors.py`.

## UC-05 — Lập và quản lý đơn nhập PO

**Tác nhân và điểm vào.** Nhân viên quản lý đơn nhập tại Purchase Orders.

**Tiền điều kiện.** Có kho, SKU, nhà cung cấp hoặc thông tin nguồn nhập cần thiết.

**Luồng chính**

1. Tạo PO, chọn kho/chủ hàng nếu áp dụng và thêm các dòng SKU/số lượng.
2. Mở đơn cho nhân viên nhận và theo dõi chi tiết/phiếu nhận.
3. Đóng hoặc mở lại đơn khi trạng thái và quyền cho phép.

**Ngoại lệ và quy tắc.** Đơn đã phát sinh nhận có ràng buộc sửa dòng. Xử lý nhận nhầm qua nghiệp vụ unreceive đủ điều kiện và đối soát tồn.

**Kết quả.** PO và số lượng còn phải nhận được ghi nhận.

**Đối chiếu.** `api/routes/admin/admin_orders.py`.

## UC-06 — Nhận hàng vào staging

**Tác nhân và điểm vào.** Nhân viên nhận dùng Mobile Receive, giám sát theo dõi trên Admin. Có thể bắt đầu từ lượt xe vào.

**Tiền điều kiện.** PO hợp lệ ở kho được cấp, có bin staging. Chuẩn bị mã SKU, lot/HSD và pallet khi quy trình yêu cầu.

**Luồng chính**

1. Quét mã PO, chọn hoặc tạo pallet nếu dùng pallet.
2. Quét SKU, nhập số lượng và lot/HSD theo mặt hàng.
3. Gửi xác nhận nhận; kiểm phiếu nhận, tồn staging và số lượng đã nhận trên PO.
4. Tiếp tục nhận phần còn lại nếu PO nhận nhiều đợt.

**Ngoại lệ và quy tắc.** Sai SKU, kho, pallet hoặc thiếu thuộc tính bắt buộc phải sửa trước khi ghi. Với hàng đợi scan trên mobile, đối chiếu lượt chờ và trạng thái gửi trước khi lặp.

**Kết quả.** Phiếu nhận và tồn staging được ghi, PO phản ánh tiến độ nhận.

**Đối chiếu.** `api/routes/receiving.py`, [Luồng đào tạo](../training-flows.md), [UAT kho](../uat-test-cases.md).

## UC-07 — Cất hàng và quản lý pallet

**Tác nhân và điểm vào.** Nhân viên cất dùng Mobile PutAway; giám sát dùng Put-away/Pallets.

**Tiền điều kiện.** Có hàng ở staging, vị trí đích khả dụng, mã pallet nếu tồn gắn pallet.

**Luồng chính**

1. Chọn hàng chờ hoặc quét pallet.
2. Xem gợi ý vị trí và quét bin đích.
3. Xác nhận SKU/lô/số lượng và quét pallet theo yêu cầu.
4. Kiểm tồn tại bin mới hoặc xem chi tiết pallet.

**Ngoại lệ và quy tắc.** Pallet không khớp, thiếu mã, bin sai kho hoặc số lượng không hợp lệ bị chặn. Việc gắn tồn, di chuyển hoặc xuất pallet qua Admin chịu quyền và ràng buộc riêng.

**Kết quả.** Tồn được chuyển sang bin đích và có thể truy lại theo pallet/vị trí.

**Đối chiếu.** `api/routes/putaway.py`, `admin_pallets.py`.

## UC-08 — Tạo đơn xuất và rà rủi ro

**Tác nhân và điểm vào.** Nhân viên Sales Orders hoặc người xử lý mục Fraud.

**Tiền điều kiện.** Có kho, SKU, số lượng, khách/địa chỉ phù hợp và quyền theo trạng thái đơn.

**Luồng chính**

1. Tạo đơn hoặc mở đơn từ nguồn tích hợp được cấu hình.
2. Kiểm chi tiết, địa chỉ, ghi chú và các cờ rủi ro.
3. Xử lý điều kiện giữ đơn và đưa đơn đủ điều kiện vào hàng đợi soạn.

**Ngoại lệ và quy tắc.** Sửa, hủy hoặc hoàn tác phụ thuộc trạng thái và quyền. Đơn giữ, thiếu hàng hoặc không hợp lệ cần xử lý trước khi tiếp tục.

**Kết quả.** Đơn có thông tin đủ cho soạn và có dấu vết nguồn.

**Đối chiếu.** `admin_orders.py`, `admin/src/pages/Fraud.jsx`.

## UC-09 — Soạn đơn theo đợt hoặc wave

**Tác nhân và điểm vào.** Giám sát in phiếu, theo dõi batch. Nhân viên soạn dùng PickScan/PickWalk/PickComplete.

**Tiền điều kiện.** SO đủ điều kiện, item có tồn khả dụng và nhân viên được cấp quyền pick ở kho.

**Luồng chính**

1. Mở hoặc tạo batch, có thể kiểm và tạo wave cho nhiều đơn.
2. Theo tác vụ tới đúng bin, quét pallet khi có chỉ định, quét SKU và xác nhận số đã lấy.
3. Xác nhận lấy thiếu khi thực tế không đủ.
4. Hoàn tất đợt và kiểm số đã lấy theo đơn.

**Ngoại lệ và quy tắc.** FEFO ưu tiên lô hết hạn sớm trong các lô đủ điều kiện. Sai bin/hàng/pallet, batch đã có người xử lý và batch kẹt cần xử lý theo phản hồi hoặc quyền giám sát.

**Kết quả.** Số thực lấy và thiếu được ghi theo tác vụ/đơn. Đợt hoàn tất đủ điều kiện chuyển đóng gói.

**Đối chiếu.** `api/routes/picking.py`, `api/services/picking_service.py`.

## UC-10 — Tra tồn và đối soát vị trí

**Tác nhân và điểm vào.** Giám sát, nhân viên kho hoặc người có quyền Inventory.

**Tiền điều kiện.** Có quyền kho và mã nhận diện SKU, lô, pallet hoặc bin cần tìm.

**Luồng chính**

1. Chọn phạm vi kho và lọc mặt hàng/vị trí.
2. Xem lượng tồn cùng lô/HSD hoặc pallet khi có.
3. Đối chiếu với receipt, tác vụ soạn, chuyển hoặc điều chỉnh khi có chênh lệch.

**Ngoại lệ và quy tắc.** Tồn ở staging, cách ly, hàng đã giữ và tồn khả dụng có ngữ nghĩa khác nhau. Chọn đúng chỉ số đã hiển thị trước khi đối chiếu.

**Kết quả.** Xác định được lượng và vị trí cần kiểm tra tiếp.

**Đối chiếu.** `api/routes/admin/admin_items.py`, [Admin Panel](../admin-panel.md).

## UC-11 — Kiểm kê và duyệt chênh lệch

**Tác nhân và điểm vào.** Giám sát lập/duyệt, nhân viên dùng Count để đếm.

**Tiền điều kiện.** Chọn kho/vị trí và người xử lý có quyền tương ứng.

**Luồng chính**

1. Tạo phiên kiểm kê.
2. Đếm thực tế và nhập số lượng, gửi kết quả.
3. Người có quyền rà số hệ thống và số thực đếm.
4. Duyệt theo luồng và kiểm tồn sau ghi nhận.

**Ngoại lệ và quy tắc.** Sai trạng thái, sai kho, thiếu quyền duyệt hoặc dữ liệu đã thay đổi cần kiểm lại. Kiểm các dòng lệch và lịch sử.

**Kết quả.** Kết quả đếm được lưu và chênh lệch được ghi nhận theo bước duyệt.

**Đối chiếu.** `api/routes/inventory.py`, [Admin Panel](../admin-panel.md).

## UC-12 — Xử lý hàng cận hoặc quá hạn

**Tác nhân và điểm vào.** Người quản lý tồn/HSD tại Expiry.

**Tiền điều kiện.** Có lô với ngày hết hạn và quyền xử lý.

**Luồng chính**

1. Xem danh sách cận hạn/hết hạn.
2. Chọn lô, đối chiếu vị trí và thực tế.
3. Thực hiện gia hạn hoặc tiêu hủy khi đủ quyền, hoặc xử lý cách ly theo vị trí phù hợp.

**Ngoại lệ và quy tắc.** Ngày mới, số lượng và lý do phải phù hợp với thao tác. Hàng không đủ điều kiện xuất cần được rà lại trước khi phân bổ.

**Kết quả.** HSD, vị trí hoặc lượng tồn phản ánh biện pháp được xác nhận.

**Đối chiếu.** `api/routes/expiry.py`, `api/routes/transfers.py`.

## UC-13 — Điều chỉnh tồn có kiểm soát

**Tác nhân và điểm vào.** Người có quyền Adjustments.

**Tiền điều kiện.** Có SKU và bin trong phạm vi kho, đã đối chiếu chênh lệch.

**Luồng chính**

1. Xác định SKU/bin/lô và số chênh.
2. Nhập giá trị và lý do trên chứng từ điều chỉnh.
3. Gửi và đối chiếu số dư cùng nhật ký.

**Ngoại lệ và quy tắc.** Sai lô, thiếu lý do, giá trị làm tồn bất hợp lệ hoặc thiếu quyền phải xử lý trước khi gửi lại.

**Kết quả.** Có chứng từ làm căn cứ cho biến động tồn.

**Đối chiếu.** [Admin Panel](../admin-panel.md), `db/schema.sql`.

## UC-14 — Chuyển bin hoặc chuyển kho trực tiếp

**Tác nhân và điểm vào.** Nhân viên kho dùng Mobile Transfer hoặc người có quyền Inter-Warehouse Transfers.

**Tiền điều kiện.** Tồn nguồn đủ và vị trí đích hợp lệ. Quyền nguồn/đích theo thao tác.

**Luồng chính**

1. Chọn hoặc quét hàng và bin nguồn.
2. Chọn bin đích hoặc cặp kho theo màn hình.
3. Nhập số lượng, xác nhận và so chênh lệch hai đầu.

**Ngoại lệ và quy tắc.** Sai kho, vị trí đích không phù hợp, hàng gắn pallet hoặc lượng vượt tồn phải xử lý theo quy tắc của thao tác.

**Kết quả.** Biến động nguồn và đích được ghi nhận. Luồng nhiều bước dùng UC-15.

**Đối chiếu.** `api/routes/transfers.py`, `admin_warehouse.py`.

## UC-15 — Chuyển kho theo TO

**Tác nhân và điểm vào.** Admin/giám sát, picker và hệ thống nhận hàng nếu triển khai tích hợp.

**Tiền điều kiện.** TO hợp lệ, có kho nguồn/đích, dòng hàng và quyền liên quan.

**Luồng chính**

1. Tạo TO từ luồng hỗ trợ, ví dụ import CSV.
2. Khởi tạo pick, nhặt hàng và gửi đợt.
3. Duyệt/từ chối đợt ở luồng legacy hoặc ghi nhận chuyển/nhận từng phần ở luồng tích hợp được cấu hình.
4. Đối soát phần thiếu và đóng đơn khi đủ điều kiện.

**Ngoại lệ và quy tắc.** Luồng legacy ghi chuyển tồn ở bước duyệt. Từ chối cho phép soạn lại hoặc short-close theo trạng thái. Luồng nhận từng phần cần đối soát chứng từ, lỗi thiếu và gửi lặp.

**Kết quả.** TO phản ánh tiến độ từng dòng và số đã chuyển/nhận theo cơ chế đang dùng.

**Đối chiếu.** [Transfer Orders](../transfer-orders.md), `api/routes/admin/admin_transfer_orders.py`.

## UC-16 — Xem hoặc chỉnh sơ đồ kho

**Tác nhân và điểm vào.** Nhân viên kho xem Simulation/Map/3D; người có quyền chỉnh sửa dùng Layout Editor.

**Tiền điều kiện.** Kho có vị trí, kệ và cấu hình sơ đồ phù hợp.

**Luồng chính**

1. Mở kho, chọn khu/kệ/bin và xem thông tin.
2. Xem đường soạn hoặc trạng thái vị trí tại màn hình hỗ trợ.
3. Người sửa layout thay đổi bố trí, kiểm hợp lệ rồi lưu và mở lại.

**Ngoại lệ và quy tắc.** Layout lỗi phải sửa hình học hoặc liên kết trước khi lưu. Dữ liệu 3D phụ thuộc layout và dữ liệu kho hiện tại.

**Kết quả.** Bản đồ hỗ trợ tìm vị trí; thay đổi layout đã lưu được tải lại.

**Đối chiếu.** [3D Warehouse View](../warehouse-3d.md), `admin_warehouse_map.py`.

## UC-17 — Đóng gói, xuất hàng và xử lý thiếu

**Tác nhân và điểm vào.** Nhân viên đóng/xuất, giám sát có quyền xử lý thiếu ở Admin.

**Tiền điều kiện.** SO đã soạn đủ điều kiện pack hoặc có hướng xử lý phần thiếu.

**Luồng chính**

1. Mở đơn tại Pack và xác minh hàng thực đã lấy.
2. Hoàn tất đóng gói.
3. Mở Ship, nhập carrier/tracking hoặc phương thức lấy hàng tương ứng, xác nhận xuất.
4. Kiểm fulfillment, tiến độ và cập nhật tồn.

**Ngoại lệ và quy tắc.** Thiếu số đã đóng, sai trạng thái hoặc short pick chưa được xử lý thì kiểm lại. Nếu giao một phần được phép, kiểm phần còn lại ở Backorders. Thao tác xuất/đảo trạng thái Admin bị giới hạn quyền và dữ liệu.

**Kết quả.** Đơn đã xuất có chứng từ fulfillment. Phần thiếu có thể được quản lý riêng và đơn đủ điều kiện có thể lập chuyến.

**Đối chiếu.** `api/routes/packing.py`, `api/routes/shipping.py`, `admin_orders.py`.

## UC-18 — Nhận hàng trả và đối soát hoàn tiền

**Tác nhân và điểm vào.** Nhân viên được cấp quyền RMA/Returns/Refunds, có thể có hệ thống nguồn.

**Tiền điều kiện.** Có đơn nguồn đủ điều kiện và chứng từ hoặc yêu cầu trả hàng tương ứng.

**Luồng chính**

1. Tra đơn nguồn và chứng từ liên quan.
2. Tạo RMA khi phù hợp, xác nhận hàng thực nhận và chọn vị trí xử lý.
3. Kiểm tồn nhận lại, số còn phải nhận và chứng từ hoàn tiền liên quan.
4. Ghi nhận thiếu, thừa hoặc hỏng trong **Chênh lệch hàng trả**. Người duyệt cần quyền tương ứng và là người khác với người ghi nhận.

**Ngoại lệ và quy tắc.** Chốt thiếu chỉ giảm phần còn chờ nhận. Hàng thừa ghi quyết định trả khách và nằm ngoài tồn RMA. Hàng hỏng đã nhận vào vị trí cách ly được giữ tại đó sau duyệt. Hoàn tiền thương mại và nhập lại vật lý được đối chiếu theo chứng từ riêng.

**Kết quả.** Truy được hàng nhận lại và chứng từ thương mại liên quan đến đơn nguồn.

**Đối chiếu.** `api/routes/admin/admin_orders.py`, `admin/src/pages/RMA.jsx`, `admin/src/pages/Refunds.jsx`.

## UC-19 — Ghi lượt xe tại cổng

**Tác nhân và điểm vào.** Nhân viên cổng và giám sát tại Mobile Gate hoặc Vehicle Movements.

**Tiền điều kiện.** Có kho và chứng từ tham chiếu phù hợp nếu gắn PO/SO.

**Luồng chính**

1. Chọn hướng nhập/xuất, ghi biển số và tham chiếu.
2. Theo dõi lượt đang mở.
3. Hoàn tất lượt khi đủ điều kiện hoặc kiểm trạng thái tự hoàn tất nếu luồng đang dùng có liên kết.

**Ngoại lệ và quy tắc.** Sai kho hoặc tham chiếu không hợp lệ cần sửa. So dữ liệu xe với PO/SO trước khi đóng lượt.

**Kết quả.** Danh sách lượt xe thể hiện hướng, kho và tiến độ.

**Đối chiếu.** `api/routes/gate.py`, `admin_vehicle_movements.py`.

## Tài liệu vận hành gốc

[Đào tạo bốn luồng](../training-flows.md) · [Admin Panel](../admin-panel.md) · [UAT kho](../uat-test-cases.md).
