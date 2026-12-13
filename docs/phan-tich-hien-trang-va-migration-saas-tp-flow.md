# TP Flow · Hiện trạng chức năng và migration sang SaaS

## Phạm vi rà soát

Đọc mã trực tiếp trên nhánh `chore/rebrand-sonloc`, tại HEAD `bd0e86a`, kèm file đã sửa và file chưa được Git theo dõi trong working tree. Những thay đổi đang làm gồm thương hiệu TP Flow, Admin Xe ra vào, demo đối soát, màn Thuê bao, giới hạn gói Kho, script pilot và mẫu Compose pilot. Bản mô tả phản ánh chức năng đã có dấu vết trong mã. Tình trạng vận hành và nghiệm thu được ghi riêng.

Kiến trúc tiếp tục dùng Python/Flask, PostgreSQL và React cho Admin/Portal. Mobile dùng React Native/Expo. Giai đoạn SaaS đầu ưu tiên một môi trường Flask và một PostgreSQL database riêng cho mỗi doanh nghiệp. Có thể dùng chung phiên bản ứng dụng và máy chủ, trong khi mỗi môi trường giữ cấu hình, thông tin kết nối, khóa, định tuyến và dữ liệu riêng.

## 1. Bản đồ chức năng hiện tại

| Nhóm | Chức năng có trong mã | Căn cứ và việc cần nghiệm thu |
| --- | --- | --- |
| Danh mục và cấu hình kho | Kho, zone, rack, bin, vị trí ưu tiên, SKU, barcode, nhà cung cấp, cấu hình lưu kho, kênh bán và thiết lập vận hành | [Admin routes](../admin/src/App.jsx), [schema](../db/schema.sql). Kiểm tra đồng nhất dữ liệu danh mục và đơn vị tính khi import. |
| Nhập kho | PO, nhận hàng theo đơn, kiểm đếm, putaway, tra cứu chứng từ và hoạt động inbound | [Receiving](../api/routes/receiving.py), [putaway](../api/routes/putaway.py), [Admin orders](../api/routes/admin/admin_orders.py). Nghiệm thu ca nhận từng phần và trả chứng từ về ERP nếu bật tích hợp. |
| Xuất kho | SO, phân bổ, phiếu soạn, batch/wave, quét soạn, đóng gói, ship, pallet và xác nhận xuất. Có backorder, RMA, refund và xử lý giao dịch bất thường trong Admin | [Admin routes](../admin/src/App.jsx), [shipping](../api/routes/shipping.py), [picking](../api/routes/picking.py), [packing](../api/routes/packing.py). Kiểm thử hàng thiếu, hoàn một phần, hủy hoặc hoàn tác xuất. |
| Tồn và điều chuyển | Tồn theo kho/vị trí, kiểm kê và duyệt, điều chỉnh, chuyển bin, lệnh chuyển kho, pallet, hạn dùng và FEFO | [Inventory](../api/routes/inventory.py), [transfers](../api/routes/transfers.py), [transfer orders](../api/routes/admin/admin_transfer_orders.py), [expiry](../api/routes/expiry.py). Đối soát tồn theo SKU, kho, bin, lô và trạng thái. |
| Phiên cổng và vận hành | Xe vào/ra, biển số, tài xế, trạng thái, PO/SO, pallet và thời điểm. Admin đã có bố cục danh sách–chi tiết. Có dashboard, bản đồ kho, mô phỏng và kho 3D | [Xe ra vào](../admin/src/pages/VehicleMovements.jsx), [API phiên cổng](../api/routes/admin/admin_vehicle_movements.py), [API bản đồ](../api/routes/warehouse_map.py). Hoàn thành phiên cổng là trạng thái vận hành. Chuyến giao hàng và trạng thái cước cần mô hình nghiệp vụ riêng. |
| Cước kho, hợp đồng và hóa đơn | Chủ hàng, hợp đồng, bảng giá, billing events, tính phí lưu kho, tạo hóa đơn theo kỳ, chi tiết, PDF và cập nhật trạng thái | [Khách hàng](../api/routes/admin/admin_customers.py), [bảng giá](../api/routes/admin/admin_rate_cards.py), [billing](../api/routes/admin/admin_billing.py), [job phí lưu kho](../api/jobs/billing_tasks.py). Xác nhận loại cước có thể tái sử dụng cho vận tải. |
| Cổng chủ hàng | Đăng nhập, đổi mật khẩu, dashboard, tồn, xem/tạo đơn, theo dõi nhập, xem hóa đơn và chi tiết. Quyền tính năng theo tài khoản | [Portal routes](../portal/src/App.jsx), [portal API](../api/routes/portal). Một chủ hàng trong một môi trường WMS là đối tượng nghiệp vụ. Một doanh nghiệp thuê SaaS có môi trường và hợp đồng thuê bao riêng. |
| Mobile | Đăng nhập, chọn kho, quét mã, nhận, putaway, phiên cổng, soạn/đóng gói/xuất, kiểm kê, điều chuyển, bản đồ kho và 3D | [Mobile navigator](../mobile/src/navigation/AppNavigator.js). Nghiệm thu với máy quét và API base URL theo doanh nghiệp. |
| Kết nối ngoài | ERP/connectors, inbound, Dockd, POS, events polling, snapshot, API token, consumer group, webhook, notification channels và log hoạt động tích hợp | [Blueprint Flask](../api/app.py), [Admin integrations](../admin/src/App.jsx), [dispatcher](../api/services/webhook_dispatcher). Nghiệm thu theo gói và theo hệ thống kết nối. |
| Quyền và truy vết | Tài khoản nhân viên, phân quyền theo trang/kho, tài khoản chủ hàng, quyền API, audit log và lịch sử hoạt động. Có gợi ý AI, trợ lý và phản hồi gợi ý | [Middleware Auth](../api/middleware/auth_middleware.py), [audit](../api/services/audit_service.py), [AI API](../api/routes/admin/admin_ai.py). Rà lại phạm vi truy cập của nhân viên, chủ hàng, token và tác vụ hỗ trợ. |
| Tác vụ nền | Đồng bộ, push fulfillment, quét hạn dùng, phí lưu kho, dọn login attempt, retention inbound, webhook và dọn dữ liệu idempotency | [Celery và lịch job](../api/jobs), [dispatcher webhook](../api/services/webhook_dispatcher). Pilot cài trực tiếp hiện tắt worker và dispatcher. Các luồng phụ thuộc chúng cần ca nghiệm thu riêng. |
| Vận tải và đối soát chuyến | Demo React có tìm, lọc, xử lý chênh lệch, chốt thử và CSV bằng dữ liệu mẫu. Có UI thật cho phiên cổng và billing kho | [Demo](../admin/src/demo/SettlementDemo.jsx), [Xe ra vào](../admin/src/pages/VehicleMovements.jsx), [billing](../api/routes/admin/admin_billing.py). Chưa thấy API và bảng nghiệp vụ cho hành trình nhiều điểm, giao từng phần, POD, cước khai báo, phiếu đối soát hoặc chốt cước vận tải. |

## 2. SaaS đã có và khoảng trống

| Chủ đề | Hiện trạng | Phần cần bổ sung |
| --- | --- | --- |
| Cấp môi trường | Script tạo DB và role riêng, khởi tạo schema, tạo Admin buộc đổi mật khẩu và cấp khóa riêng. API chạy local theo cấu hình được cấp. Mẫu Compose gồm API, Admin và Portal | Danh mục môi trường theo doanh nghiệp, quản lý phiên bản và địa chỉ, kiểm tra sẵn sàng, thao tác cấp có thể chạy lại an toàn, ghi kết quả từng bước. |
| Gói và hạn mức | Gói `warehouse` qua cấu hình môi trường. API chặn một số blueprint tích hợp, kiểm tra giới hạn kho khi tạo hoặc kích hoạt lại kho | Danh mục gói, quyền tính năng chung cho UI/API/job, danh sách quyền theo endpoint, đồng bộ phiên bản quyền và log thay đổi. Cần kiểm tra cả API quản trị tích hợp và đường chạy nền ngoài những blueprint đang bị chặn. |
| Thuê bao | API/Admin lưu ngày gia hạn, trạng thái thanh toán thủ công, lịch sử trước/sau, người sửa và revision chống ghi đè. Có thêm bản operator thử nghiệm độc lập. CSDL thuê bao là SQLite riêng | Quản lý gói/hạn mức hiệu lực, trạng thái vòng đời, nhắc hạn, kỳ thu phí, mã thanh toán đối chiếu và phân biệt lịch sử vận hành với lịch sử tiền. Chuẩn hóa một đường ghi thuê bao trước khi có nhiều operator hoặc tự động hóa. |
| Tách dữ liệu | Hai pilot local dùng database, role và khóa riêng. Đã có kết quả thử trước đây cho login, chặn token chéo và phục hồi Alpha | Ma trận cách ly trong điều kiện sát vận hành, gồm Portal, PDF, báo cáo, tác vụ nền/webhook, Redis/queue, tệp thương mại và giao diện quản trị. Nghiệm thu cookie theo hostname riêng. |
| Vận hành sản xuất | Có Compose production, proxy và runbook. Production Compose dùng tên container cố định. Pilot Compose dùng PostgreSQL bên ngoài và không mang worker | Phát hành bằng image/version cố định, tách hostname và runtime theo doanh nghiệp, cảnh báo sức khỏe, phiên bản schema, độ trễ worker và backup. Chạy thử Compose hai môi trường trước khi mở internet. |

Phí thuê bao TP Flow, cước doanh nghiệp thu của chủ hàng và cước phải trả nhà vận tải là ba khoản khác nhau. Thiết kế dữ liệu và báo cáo cần lưu riêng từng khoản và giữ liên kết tới nguồn tính.

## 3. Migration mã nguồn, database và khách thử nghiệm

### 3.1. Chốt bản phát hành và đường nâng cấp

1. Chốt một commit hoặc release snapshot bao gồm các file chưa commit đã duyệt. Lưu cùng mã nguồn phiên bản build Admin, Portal, API, Mobile tương thích và schema đích. So sánh SHA trước khi nâng từng môi trường.
2. Repo có 90 tệp SQL trong `db/migrations`, từ `008_wave_picking.sql` đến `097_ai_feedback.sql`. [Schema tổng](../db/schema.sql) được dùng để dựng mới, gồm baseline đến 097 theo [script seed](../scripts/seed_prodlike.py). [Tài liệu nâng cấp](deployment.md#upgrading) mô tả rebuild và các mốc cũ. Chưa thấy một runner có sổ migration theo từng môi trường. Không áp nguyên cả thư mục migration lên DB đã sinh từ schema tổng.
3. Tạo inventory phiên bản thực tế của từng DB dựa trên bản đã triển khai và các dấu hiệu schema kiểm chứng được. Thêm sổ phiên bản theo migration, checksum và thời điểm hoàn tất. Các DB mới được đánh dấu baseline sau khi đối chiếu đúng schema. DB cũ áp các bước còn thiếu theo thứ tự, với cơ chế khóa để chỉ một job nâng cấp tại một thời điểm.
4. Chạy thử hai đường trên DB tách biệt: dựng mới tại baseline và nâng từ phiên bản nguồn đại diện. Với thay đổi lớn, lập phương án thêm cột/tables tương thích trước, backfill theo đợt, kiểm tra rồi mới siết ràng buộc. Đo lock, thời gian và dung lượng. Mốc [v1.5.0](runbooks/v1.5.0-migration.md) chỉ áp dụng cho các migration phạm vi của runbook đó.

### 3.2. Di chuyển dữ liệu nghiệp vụ

| Thứ tự | Nhóm dữ liệu | Kiểm tra trước khi mở lại |
| --- | --- | --- |
| 1 | Kho, vị trí, SKU, barcode, đơn vị, nhà cung cấp, chủ hàng, thiết lập kho và bảng mã | Khóa tự nhiên/mã ngoài không trùng, quan hệ kho–bin hợp lệ, hồ sơ chưa map được có báo cáo. |
| 2 | Tồn đầu kỳ, lô/hạn dùng, pallet, PO/SO đang mở, pick/receipt/fulfillment đang diễn ra, kiểm kê và chuyển kho | Đối chiếu tổng và chênh lệch theo kho/bin/SKU/lô. Chốt cách xử lý chứng từ dở dang và tồn đã giữ chỗ. |
| 3 | Hợp đồng, bảng giá, billing events, hóa đơn, hạng mục cước và lịch sử cần lưu | Đối chiếu số lượng và tổng tiền theo chủ hàng, kỳ, trạng thái và tiền tệ. Giữ nguyên nguồn chứng từ và bằng chứng đã chốt. |
| 4 | Người dùng, quyền kho/trang, tài khoản portal, token, webhook, tích hợp và tác vụ đang chờ | Thử đăng nhập, phân quyền, truy cập chéo. Chọn rõ dữ liệu mã hóa cần giữ khóa cũ hoặc cần cấp lại token/secret. Xác nhận cutoff trước khi bật lại webhook/worker để tránh phát trùng. |
| 5 | Thuê bao, log vận hành, tệp đính kèm/POD nếu sử dụng, khoá và cấu hình khôi phục | Sao lưu riêng từng loại. Kiểm tra đường dẫn, quyền và khôi phục một doanh nghiệp độc lập. Chuyển dữ liệu SQLite sang hệ quản trị trung tâm khi đã có yêu cầu vận hành tương ứng. |

Nếu một nguồn chứa nhiều doanh nghiệp, xác định quy tắc phân tách ở tầng dữ liệu trước: đối chiếu kho, chủ hàng, đơn, hóa đơn, hàng đợi và tệp. Không suy ra ranh giới doanh nghiệp từ một cột `customer_id` hoặc `warehouse_id` đơn lẻ. Ghi nguồn/đích, khóa idempotency và các bản ghi lỗi của mỗi lần import. Dữ liệu nguồn của chuyến và cước khai báo vẫn cần doanh nghiệp xác nhận.

### 3.3. Pilot và cutover

1. Sao lưu thử DB nguồn, cấu hình, khóa cần để đọc dữ liệu và tệp. Phục hồi vào môi trường riêng, ghi thời gian và kết quả đối soát.
2. Nghiệm thu Alpha/Beta trên dữ liệu giả với một bản build. Nghiệm thu nhập một phần, xuất/hoàn, chuyển kho, portal, giới hạn gói, quyền người dùng và backup/restore. Bật thử worker/webhook với đích thử từng doanh nghiệp.
3. Với khách thật, duyệt cửa sổ chuyển, người ký nghiệm thu, thời điểm khóa ghi nguồn và quy tắc đồng bộ phần thay đổi cuối. Chuyển định tuyến sau khi đối soát. Ghi rõ điều kiện quay lại và cách xử lý bản ghi đã phát sinh ở đích trước khi rollback.

## 4. Chức năng SaaS cần thêm theo thứ tự

| Ưu tiên | Hạng mục | Kết quả bàn giao |
| --- | --- | --- |
| P0 | Danh mục doanh nghiệp và môi trường | Mã và trạng thái doanh nghiệp, địa chỉ Admin/Portal, gói, phiên bản app/schema, tình trạng health và lịch sử cấp môi trường. |
| P0 | Kiểm soát gói và vòng đời thuê bao | Gói có phiên bản, quyền và hạn mức, thời gian hiệu lực, kỳ gia hạn, thời gian gia hạn tạm, mô hình đang chạy/tạm ngưng/kết thúc. Mô tả rõ quyền xuất dữ liệu khi hết hạn. |
| P0 | Nâng cấp và vận hành từng doanh nghiệp | Sổ migration, chạy thử trên bản sao, phát hành theo đợt, backup/restore có kết quả, dashboard theo dõi sự cố và nhật ký thao tác vận hành. |
| P1 | Nhập dữ liệu có kiểm tra và bàn giao | Mẫu Excel/CSV, xem trước mapping, báo lỗi theo dòng, import có thể chạy lại, báo cáo đối chiếu, mời Admin và tài khoản chủ hàng. |
| P1 | Quản trị gia hạn và thanh toán | Tìm theo mã doanh nghiệp, lọc trạng thái thanh toán và ngày đến hạn. Phần đã bổ sung ở Admin dùng mốc ngày từ API, gồm quá hạn, hôm nay, 7 ngày tới và còn hạn. Các bước sau gồm nhắc hạn, đối soát thanh toán, biên nhận, thu phí định kỳ và báo cáo doanh thu thuê bao. |
| P1 | Vận tải và giao hàng | Đơn vận chuyển, chuyến/điểm giao nhiều SO, nhà vận tải, điều xe, giao một phần, giao lại/hoàn, POD và lịch sử trạng thái. |
| P1 | Đối soát và chốt cước | Cước khai báo, bảng giá theo hiệu lực, phụ phí, ghi lý do chênh lệch, duyệt/chốt đúng một lần, xuất bảng kê và liên kết hóa đơn. Dùng bố cục Admin đã duyệt. |
| P2 | Khả năng tự phục vụ | Quản lý người dùng/gói có giới hạn, xuất dữ liệu, kết nối ERP, tra cứu mức sử dụng, hỗ trợ và cấu hình nhận diện theo doanh nghiệp khi có nhu cầu. |

Thông tin cần chốt trước P0/P1 gồm doanh nghiệp nguồn và môi trường đích, nguồn dữ liệu chuyến/cước, mục tiêu phục hồi và thời gian dừng chấp nhận được, chính sách hết hạn và những tích hợp sẽ bật cho từng gói.

Tham chiếu kế hoạch triển khai hiện có tại [SaaS TP Flow](ke-hoach-saas-logistics.md) và [kế hoạch Admin](ke-hoach-admin-tp-flow.md).

## 5. Kế hoạch thực hiện

| Đợt | Phạm vi | Tiêu chí hoàn thành |
| --- | --- | --- |
| P0.1 | Danh mục doanh nghiệp và môi trường đang phục vụ trong Admin. Một hồ sơ chính theo mã doanh nghiệp, dùng cùng mã với Thuê bao. | Operator lập và cập nhật được hồ sơ, trạng thái vận hành và phiên bản khai báo. Ghi lịch sử trong cùng giao dịch, từ chối bản cập nhật cũ và giữ hồ sơ thuê bao hiện có. |
| P0.2 | Kiểm kê schema, sổ migration PostgreSQL, backup và restore. | Kiểm chứng đường dựng DB mới và đường nâng bản sao. Chỉ gắn baseline đã kiểm chứng; báo lỗi khi migration thay đổi checksum hoặc thiếu bước trước. |
| P0.3 | Quản lý gói, hạn mức và hiệu lực thuê bao. | Bật/tắt quyền theo gói nhất quán giữa Admin, API và tác vụ nền. Có ca nghiệm thu thay đổi hạn mức, gia hạn, tạm ngưng và xuất dữ liệu. |
| P1 | Onboarding, import, gia hạn, vận tải và đối soát. | Chạy một kỳ đối soát có nguồn dữ liệu xác nhận, chứng từ và lịch sử chốt. Nhóm QA nghiệm thu với hai doanh nghiệp thử. |

P0.1 ghi nhận thông tin do operator khai báo. Phiên bản, trạng thái và địa chỉ trong hồ sơ dùng để lập lịch và đối chiếu trước khi nâng cấp. Kết quả phát hiện tự động từ endpoint tin cậy, thao tác cấp hoặc tạm ngưng runtime và sổ migration là hạng mục tiếp theo.
