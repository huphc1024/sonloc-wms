# 01. Danh mục chức năng

[Mục lục](README.md) · [Use case kho](02-use-case-kho.md) · [Use case dịch vụ](03-use-case-dich-vu.md)

## Tác nhân và quyền

| Tác nhân | Phạm vi mặc định hoặc điều kiện |
| --- | --- |
| Admin doanh nghiệp | Vai trò DB `ADMIN`. Quản trị tenant. Tính năng vẫn chịu điều kiện gói hoặc cấu hình khi áp dụng. |
| Giám sát kho | Persona `USER` với quyền theo trang, chức năng mobile, kho và quyền ngoại lệ được cấp. Duyệt hoặc xử lý ngoại lệ theo quyền. |
| Nhân viên nhập / soạn / đóng / xuất / kiểm kê / cổng | Persona `USER`. Tập thao tác tùy `allowed_functions` và kho được gán. Ca làm việc có thể cần quyền chấm công riêng. |
| Điều phối giao hàng | Nhân viên có quyền trang chuyến giao và phạm vi kho. Xem số liệu cước hạn chế và chốt cước cần thêm quyền `billing`. |
| Kế toán 3PL | Nhân viên có quyền `billing` để xử lý chủ hàng, hợp đồng, biểu giá và hóa đơn. |
| Quản lý chấm công | Được cấp quyền quản lý ca và bảng công theo kho. |
| Chủ hàng | Tài khoản portal thuộc một `customer_id`. Dùng quyền `inventory`, `orders`, `inbound`, `invoices` theo cấp phát. |
| Kỹ thuật tích hợp | Nhân viên quản trị connector, token, scope, đăng ký webhook và theo dõi sự kiện. Hệ thống bên ngoài dùng thông tin xác thực của tích hợp tương ứng. |
| Operator SaaS / Ops | Operator quản lý hồ sơ môi trường và thuê bao. Ops trên host cấp DB, xác minh, giám sát và phục hồi. |

Quyền hiển thị menu giúp tìm chức năng. Khi nghiệm thu, kiểm cả thao tác trực tiếp ở API cho người thiếu quyền trang, sai kho hoặc sai chủ hàng. Xem [ma trận quyền gốc](../role-matrix.md).

## Admin web

Đường dẫn dưới đây tương đối với địa chỉ Admin. Trang con phụ thuộc chức năng và quyền của trang cha.

| Nhóm | Đường dẫn | Chức năng | Use case |
| --- | --- | --- | --- |
| Phiên làm việc | `/login`, `/change-password` | Đăng nhập, đổi mật khẩu lần đầu hoặc theo yêu cầu, kết thúc phiên. | UC-01 |
| Tổng quan | `/`, `/settings` | Chỉ số kho, bán hàng, năng suất, cấu hình và tùy chọn giao diện; tra cứu nhanh theo quyền. | UC-02, UC-39 |
| Tồn | `/inventory`, `/expiry`, `/adjustments` | Tra tồn theo hàng/vị trí/lô, lọc HSD, xử lý tồn hết hạn theo quyền, điều chỉnh có lý do. | UC-10, UC-12, UC-13 |
| Kiểm kê | `/cycle-counts`, `/count-approvals` | Tạo phiên, gửi thực đếm, rà và duyệt chênh lệch. | UC-11 |
| Sơ đồ | `/warehouse-simulation`, `/warehouse-3d` | Mô phỏng, xem bin/tuyến pick, chỉnh và kiểm tra layout khi được cấp quyền. | UC-16 |
| Cấu trúc kho | `/data`, `/data/warehouses`, `/data/zones`, `/data/bins`, `/data/preferred-bins` | Kho, khu, bin, vị trí ưu tiên. Các URL cũ `/warehouses`, `/zones`, `/bins`, `/preferred-bins` chuyển vào nhóm Dữ liệu. | UC-03 |
| Dữ liệu hàng và nguồn cung | `/items`, `/vendors`, `/imports` | SKU, barcode, thuộc tính lô/HSD, chủ hàng, nhà cung cấp và nhập CSV theo mẫu được hỗ trợ. | UC-04 |
| Nhập | `/purchase-orders`, `/receiving`, `/putaway`, `/pallets` | PO/dòng PO, lịch sử nhận, xử lý nhận sai, staging, gợi ý vị trí, pallet và tình trạng hàng trên pallet. | UC-05, UC-06, UC-07 |
| Đơn xuất | `/sales-orders`, `/fraud`, `/backorders` | Tạo/sửa đơn theo trạng thái và quyền; rà đơn có cờ rủi ro; đưa vào hàng đợi; xử lý thiếu hàng, giao một phần, hủy hoặc hoàn tác khi đủ điều kiện. | UC-08, UC-09, UC-17 |
| Phiếu và đợt soạn | `/picking-tickets`, `/picking-tickets/:soId/print`, `/picking-tickets/print-all`, `/picking-batches` | In phiếu riêng/hàng loạt, theo dõi đợt, xử lý đợt kẹt theo quyền. | UC-09 |
| Bán tại quầy | `/pos-activity` | Danh sách và tổng hợp chứng từ POS đã vào hệ thống. | UC-32 |
| Hàng trả | `/returns`, `/returns/rma`, `/returns/refunds`; `/rma` chuyển hướng | Tra chứng từ RMA/hoàn tiền, liên hệ đơn nguồn, nhận hàng trả theo điều kiện. | UC-18 |
| Chuyển kho | `/inter-warehouse-transfers`, `/transfer-orders` | Chuyển trực tiếp, tạo và xử lý TO, duyệt đợt, đối soát nhận từng phần theo mô hình chuyển được dùng. | UC-14, UC-15 |
| Cổng kho | `/vehicle-movements` | Theo dõi xe vào/ra cho nhập hoặc xuất, hoàn tất lượt xe. | UC-19 |
| Vận tải | `/delivery-trips` | Lập chuyến thủ công hoặc ghép đơn, tuyến xem trước, điều phối, bằng chứng giao, tính và chốt cước. | UC-20, UC-21, UC-22 |
| Chấm công | `/attendance`, `/attendance/scan` | Ca theo kho, QR, xác nhận vào/ra, bảng công và chỉnh/xuất công. | UC-23 |
| Khảo sát | `/prospects` | Lưu địa điểm/khách tiềm năng FulfillTrack, trạng thái theo dõi và lập tuyến khảo sát. | UC-24 |
| Chủ hàng và 3PL | `/customers`, `/rate-cards`, `/rentals`, `/invoices` | Chủ hàng, hợp đồng, nhóm chiết khấu, biểu giá, thuê kho/khu/pallet, sự kiện phí, hóa đơn và PDF. | UC-25, UC-26, UC-27 |
| Tài khoản | `/users`, `/customer-users` | Nhân viên, phân quyền trang/kho/chức năng và quyền ngoại lệ; tài khoản portal và quyền theo chủ hàng. | UC-28 |
| Kết nối | `/integrations`, `/api-tokens`, `/inbound`, `/consumer-groups` | Connector, cấu hình kết nối, đồng bộ, token/scope, hoạt động inbound và nhóm đọc sự kiện. | UC-31, UC-32 |
| Xuất sự kiện | `/webhooks`, `/channels`, `/notifications` | Webhook, trạng thái giao/DLQ, kênh và tồn khả dụng theo kênh, cấu hình/gửi thử thông báo. | UC-33 |
| Giám sát và trợ lý | `/audit-log`, `/ai-assistant` | Tra nhật ký; trợ lý truy vấn nghiệp vụ và gợi ý tại các màn hình hỗ trợ. | UC-34, UC-39 |
| SaaS | `/service/overview`, `/service/subscriptions`, `/service/environments` | Tổng quan gói và thiết lập kho, hồ sơ tenant, yêu cầu cấp mới, theo dõi dịch vụ, đổi gói, gia hạn và thanh toán. Màn thanh toán là một phần của luồng thuê bao. | UC-35–UC-38 |

## Mobile và cổng khách hàng

| Kênh | Màn hình hoặc đường dẫn | Use case |
| --- | --- | --- |
| Mobile | Login, Home, ChangePassword | UC-01 |
| Mobile | Receive, PutAway, Gate | UC-06, UC-07, UC-19 |
| Mobile | PickScan, PickWalk, PickComplete, PackShip, Pack, Ship | UC-09, UC-17 |
| Mobile | Count, Transfer | UC-11, UC-14 |
| Mobile | Map, ZoneMap, RackMap, Warehouse3D | UC-16 |
| Portal | `/login`, `/change-password`, `/` | UC-01, UC-28 |
| Portal | `/inventory`, `/inbound` | UC-29 |
| Portal | `/orders`, `/orders/:soNumber`, `/invoices`, `/invoices/:invoiceNumber` | UC-30 |
| Portal | `/order-requests`, `/reports` | Gửi và theo dõi yêu cầu xuất hàng, xem nhập xuất và tuổi tồn theo quyền. |

## API và tác vụ nền

| Bề mặt | Chức năng | Use case |
| --- | --- | --- |
| `/api/auth`, `/api/admin`, `/api/warehouses`, `/api/lookup` | Phiên nhân viên, điều hành, kho được truy cập, tra barcode/tham chiếu. | UC-01–UC-28, UC-39 |
| `/api/receiving`, `/api/putaway`, `/api/picking`, `/api/packing`, `/api/shipping`, `/api/inventory`, `/api/transfers` | Nghiệp vụ scan và cập nhật tồn/chứng từ. | UC-06–UC-17 |
| `/api/pallets`, `/api/gate`, `/api/expiry`, `/api/warehouse-map` | Tiện ích pallet, cổng, HSD, sơ đồ kho. | UC-07, UC-12, UC-16, UC-19 |
| `/api/portal/auth`, `/api/portal` | Phiên và dữ liệu theo chủ hàng. | UC-28–UC-30 |
| `/api/v1/inbound`, `/api/v1/events`, `/api/v1/snapshot`, `/api/v1/dockd`, `/api/v1/pos`, `/api/v1/dashboard` | Ghi inbound, đọc luồng sự kiện/ảnh chụp, nghiệp vụ đối tác Dockd/POS và chỉ số tích hợp. | UC-02, UC-31–UC-33 |
| Celery worker/beat và tiến trình tích hợp | Đồng bộ, chốt phí lưu theo ngày, tác vụ HSD/dọn dữ liệu, phát sự kiện và giao webhook khi dịch vụ tương ứng chạy. | UC-12, UC-27, UC-32, UC-33, UC-39 |
| API operator, CLI và lịch Ops | Cấp tenant, theo dõi runtime, backup/restore, nhắc gia hạn và áp đổi gói theo quy trình vận hành. | UC-35–UC-39 |

## Điều kiện triển khai

| Chức năng | Phụ thuộc cần xác nhận |
| --- | --- |
| Cổng khách và mobile | Frontend portal hoặc Expo được chạy và trỏ đúng API, tài khoản và phạm vi dữ liệu đã cấp. Báo cáo cần quyền `reports`. GPS của cổng nhân viên web cần HTTPS và quyền vị trí của trình duyệt. |
| Chuyến giao | `WMS_DELIVERY_TRIPS_ENABLED`, API tenant có schema phù hợp và gói cho phép ghi chuyến khi áp quản lý theo gói. Ghép xe cần migration 108 trên DB nâng cấp. |
| Gói SaaS quản lý | WMS Kho mặc định 1 kho hoạt động và Kho + Vận tải mặc định 2 kho hoạt động. Gói Kho + Vận tải mở quyền ghi chuyến. Hai gói quản lý hiện loại trừ các blueprint `dockd`, `inbound`, `polling`, `pos`, `snapshot`. Kiểm hạn mức hiệu lực của tenant nếu có cấu hình riêng. |
| Chấm công QR | Schema chấm công từ migration 105, `WMS_ATTENDANCE_ENABLED=1`, quyền kho và thiết bị quét. |
| Tuyến đường bộ | Cấu hình Google Routes API. Điều phối xếp thứ tự điểm. |
| AI | Cấu hình chế độ, quyền, hạn mức; nhánh LLM phụ thuộc provider được bật. |
| Billing nền và webhook | Lịch Celery/worker hoặc dispatcher tương ứng và cấu hình đích nhận. |
| SaaS và payOS | Console và sổ operator riêng, cấu hình host/tenant, kết nối thanh toán nếu tạo link payOS. |

Nguồn đối chiếu: `admin/src/App.jsx`, `portal/src/App.jsx`, `mobile/src/navigation/AppNavigator.js`, `api/app.py`, `api/routes/`, `api/constants.py`.
