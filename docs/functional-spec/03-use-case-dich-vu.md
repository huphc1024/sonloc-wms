# 03. Use case giao hàng, 3PL, tích hợp và quản trị

[Mục lục](README.md) · [Danh mục](01-danh-muc.md) · [Sơ đồ](04-so-do.md) · [Nghiệm thu](05-nghiem-thu.md)

Chọn đúng môi trường khi kiểm thử. Luồng thu phí 3PL nằm trong dữ liệu nghiệp vụ tenant; gia hạn thuê bao nằm trong sổ vận hành SaaS.

## UC-20 — Lập chuyến và ghép đơn

**Tác nhân và điểm vào.** Điều phối ở Chuyến giao hàng → Tạo chuyến.

**Tiền điều kiện.** Gói hỗ trợ ghi chuyến, kho được cấp, đơn đã xuất đủ điều kiện. Ghép xe cần thông tin đóng kiện và giới hạn xe.

**Luồng chính**

1. Chọn đơn thủ công hoặc khai báo ngày/vùng/khung giờ, số kiện, kg và m³ rồi tìm nhóm ghép.
2. Kiểm tổ hợp đơn, tải và khung giờ chung.
3. Sắp điểm giao, xem tuyến nếu có tọa độ và tạo chuyến nháp.

**Ngoại lệ và quy tắc.** Ghép yêu cầu cùng kho, ngày, khu vực, khung giờ giao nhau có thời lượng dương và đủ cả kg/m³. Máy chủ kiểm lại lúc tạo; nhóm cũ cần lấy lại nếu điều kiện đổi.

**Kết quả.** Có chuyến nháp và thứ tự điểm giao theo lựa chọn được chấp nhận.

**Đối chiếu.** [Ghép xe](../delivery-load-consolidation.md), [Lập tuyến](../route-planning.md).

## UC-21 — Điều phối thực giao và lưu kết quả

**Tác nhân và điểm vào.** Điều phối viên thao tác tại chi tiết chuyến giao.

**Tiền điều kiện.** Chuyến nháp hợp lệ và có các điểm giao đã chọn.

**Luồng chính**

1. Rà thông tin chuyến và điều phối xuất phát.
2. Ghi kết quả lần giao theo điểm và thông tin bằng chứng/POD theo màn hình.
3. Hoàn tất giao khi đã xử lý kết quả tại các điểm và đủ điều kiện chuyển trạng thái.

**Ngoại lệ và quy tắc.** Giao thất bại hoặc cần giao lại phải phản ánh ở lần giao; đối chiếu điều kiện hoàn tất và tránh coi một lượt thất bại là đã giao.

**Kết quả.** Chuyến và các lần giao có lịch sử để đối soát cước.

**Đối chiếu.** `api/services/delivery_trips.py`, `admin/src/pages/deliveryTrips/TripDetail.jsx`.

## UC-22 — Áp biểu cước và chốt chuyến

**Tác nhân và điểm vào.** Điều phối hoặc người đối soát được cấp quyền chuyến giao.

**Tiền điều kiện.** Có quyền chuyến giao và `billing`, chuyến đã giao, thông tin giao/kiện và biểu cước hoặc khoản chi phí phù hợp.

**Luồng chính**

1. Rà biểu cước vận tải và dữ liệu chuyến.
2. So kết quả giao, các khoản phí và bằng chứng.
3. Chốt chuyến khi đủ dữ liệu và kiểm lại chi tiết sau chốt.

**Ngoại lệ và quy tắc.** Biểu cước vận tải dùng trong chuyến, biểu giá billing 3PL dùng cho chủ hàng. Thiếu điều kiện chốt cần bổ sung và so số liệu trước khi xác nhận.

**Kết quả.** Chuyến sang trạng thái đã chốt theo API và lưu cơ sở đối soát.

**Đối chiếu.** `api/services/delivery_rates.py`, `api/services/delivery_trips.py`.

## UC-23 — Chấm công QR

**Tác nhân và điểm vào.** Quản lý lập ca, nhân viên chấm vào/ra bằng điện thoại.

**Tiền điều kiện.** Đã bật tính năng, có quyền và đúng kho; thời điểm chấm trong cửa sổ của ca.

**Luồng chính**

1. Quản lý tạo ca và mở QR tại kho.
2. Nhân viên quét bằng camera, đăng nhập nếu cần và xác nhận vào/ra.
3. Quản lý xem bảng công, chỉnh kèm lý do hoặc xuất CSV.

**Ngoại lệ và quy tắc.** QR hết hạn sau 45 giây. Gửi lại giữ mốc đã ghi. Chặn sai kho, hai ca mở đồng thời, ra trước vào, tự chỉnh công. Thời điểm do máy chủ quyết định.

**Kết quả.** Một bản ghi công theo nhân viên/ca với lịch sử chỉnh. Bảng công phục vụ đối soát giờ.

**Đối chiếu.** [Chấm công QR](../qr-attendance.md).

## UC-24 — Quản lý khảo sát và điểm tiềm năng

**Tác nhân và điểm vào.** Nhân viên khảo sát dùng Prospects/FulfillTrack.

**Tiền điều kiện.** Có quyền trang, nguồn dữ liệu điểm và tọa độ khi cần xem bản đồ.

**Luồng chính**

1. Tạo hoặc cập nhật địa điểm, thông tin khảo sát và trạng thái theo dõi.
2. Thêm nhiều điểm vào tuyến khảo sát, xếp thủ công.
3. Tính đường bộ khi có đủ điểm và Google Routes đã cấu hình.

**Ngoại lệ và quy tắc.** Thiếu tọa độ hoặc Google Routes lỗi thì xử lý vị trí/kết nối. Kết quả đường bộ cũ hết hiệu lực khi đổi điểm/thứ tự. Tuyến khảo sát áp dụng trong phiên làm việc trên trang.

**Kết quả.** Danh sách khảo sát lưu tiến độ; người dùng thấy thứ tự điểm và tuyến xem trước.

**Đối chiếu.** [Khảo sát FulfillTrack](../fulfilltrack-prospect-survey.md), [Lập tuyến](../route-planning.md).

## UC-25 — Thiết lập chủ hàng, hợp đồng và biểu giá 3PL

**Tác nhân và điểm vào.** Kế toán 3PL tại Customers và Rate Cards.

**Tiền điều kiện.** Đã có dữ liệu pháp nhân, kho, kỳ tính, loại phí và mức giá thống nhất.

**Luồng chính**

1. Tạo chủ hàng, nhóm chiết khấu nếu áp dụng.
2. Tạo/chỉnh hợp đồng với kỳ và hiệu lực.
3. Cấu hình biểu giá theo loại dịch vụ và kho, đối chiếu liên kết chủ hàng.

**Ngoại lệ và quy tắc.** Kiểm ngày hiệu lực, đơn vị, tiền tệ và biểu giá thực tế áp dụng. Hiệu lực và hợp đồng ảnh hưởng tập phí dùng để lập hóa đơn.

**Kết quả.** Có hồ sơ khách và cơ sở tính phí; hợp đồng có thể xuất PDF tại chức năng hỗ trợ.

**Đối chiếu.** `api/routes/admin/admin_customers.py`, `admin_rate_cards.py`.

## UC-26 — Đặt thuê kho, khu hoặc pallet

**Tác nhân và điểm vào.** Kế toán 3PL tại Rentals.

**Tiền điều kiện.** Có chủ hàng, hợp đồng phù hợp và đối tượng thuê khả dụng.

**Luồng chính**

1. Chọn tài sản/phạm vi thuê, kỳ thuê, biểu giá theo ngày, theo tháng hoặc theo bậc, cùng mức cọc thỏa thuận.
2. Xác nhận lịch, ghi trả hoặc hủy theo trạng thái.
3. Chốt phí và kiểm đúng hợp đồng khi lập hóa đơn.
4. Ghi thu, hoàn cọc hoặc khoản bồi thường hư mất kèm chứng từ.

**Ngoại lệ và quy tắc.** Chặn lịch trùng tài sản hoặc xung đột nguyên kho/khu cùng kỳ. Kỳ thuê nằm trong hiệu lực. Hủy không phát sinh phí. Nếu hợp đồng bao lưu pallet, đối soát phạm vi/ngày để tránh thu hai lần.

**Kết quả.** Lịch thuê và phí theo ngày được ghi nhận; chốt lại không tạo thêm phí ngày đã có.

**Đối chiếu.** [Thuê kho và pallet](../warehouse-pallet-rentals.md).

## UC-27 — Tính phí 3PL và phát hành hóa đơn

**Tác nhân và điểm vào.** Kế toán 3PL và tác vụ chạy nền theo cấu hình.

**Tiền điều kiện.** Có hợp đồng/biểu giá và sự kiện phí hoặc dữ liệu thuê đủ kỳ.

**Luồng chính**

1. Rà sự kiện handling, pick, lưu kho và thuê phát sinh.
2. Tạo hóa đơn theo kỳ hợp đồng.
3. Đối chiếu dòng phí, tổng và tiền tệ, xem PDF rồi phát hành khi đủ điều kiện.

**Ngoại lệ và quy tắc.** Job lưu theo ngày cần được chạy. Thiếu liên kết chủ hàng hoặc kỳ không đúng phải đối soát trước khi phát hành. Portal hiển thị hóa đơn đủ trạng thái phát hành.

**Kết quả.** Hóa đơn liên kết các dòng phí đúng chủ hàng và kỳ, có thể đối chiếu từ Portal theo quyền.

**Đối chiếu.** `api/routes/admin/admin_billing.py`, `api/jobs/billing_tasks.py`, [Luồng đào tạo](../training-flows.md).

## UC-28 — Cấp tài khoản và phân quyền

**Tác nhân và điểm vào.** Admin quản trị Users hoặc Customer Users.

**Tiền điều kiện.** Xác định loại tài khoản và phạm vi sử dụng.

**Luồng chính**

1. Tạo nhân viên với vai trò, kho, trang, chức năng mobile và quyền ngoại lệ thực sự cần.
2. Với chủ hàng, tạo tài khoản portal gắn đúng khách, cấp quyền từng nhóm dữ liệu và gắn chủ dữ liệu nếu cần.
3. Thử đăng nhập và kiểm quyền được cấp/bị từ chối.

**Ngoại lệ và quy tắc.** Tài khoản portal có phiên riêng. Tài khoản mới có thể bị yêu cầu đổi mật khẩu. Quyền nhìn thấy màn hình phải khớp phạm vi API.

**Kết quả.** Người dùng truy cập đúng kênh, đúng chức năng và phạm vi.

**Đối chiếu.** [Ma trận quyền](../role-matrix.md), `admin_users.py`, `admin_customer_users.py`.

## UC-29 — Chủ hàng tra cứu tồn và nhập

**Tác nhân và điểm vào.** Chủ hàng dùng Portal Inventory/Inbound.

**Tiền điều kiện.** Tài khoản được cấp đúng tính năng; SKU/PO đã gán đúng chủ hàng.

**Luồng chính**

1. Mở tồn và lọc theo thông tin mặt hàng/lô/HSD hỗ trợ.
2. Mở nhập để tra chứng từ thuộc chủ hàng.
3. So dữ liệu với báo cáo nghiệp vụ đã thống nhất.

**Ngoại lệ và quy tắc.** Dữ liệu của khách khác bị loại. Portal tồn không hiển thị bin/zone nội bộ. Thiếu quyền hoặc thiếu gán chủ có thể làm màn hình rỗng hoặc bị từ chối.

**Kết quả.** Chủ hàng xem được dữ liệu của mình trong phạm vi hợp đồng/quyền đã cấp.

**Đối chiếu.** `api/routes/portal/portal_inventory.py`, [Ma trận quyền](../role-matrix.md).

## UC-30 — Chủ hàng theo dõi đơn xuất và xem hóa đơn

**Tác nhân và điểm vào.** Chủ hàng dùng Portal Orders/Invoices. Nhân viên kho xử lý SO từ Admin.

**Tiền điều kiện.** Có quyền Orders hoặc Invoices tương ứng, đã có SO hoặc hóa đơn gắn đúng chủ hàng.

**Luồng chính**

1. Mở danh sách đơn xuất thuộc chủ hàng.
2. Mở chi tiết để xem tiến độ và số lượng từng dòng.
3. Xem hóa đơn đã phát hành nếu có quyền hóa đơn.

**Ngoại lệ và quy tắc.** Cổng lọc dữ liệu theo chủ hàng và ẩn hóa đơn nháp. Chủ hàng có quyền đơn xuất có thể vào **Yêu cầu xuất hàng**, chọn kho đã liên kết, nhập địa chỉ và SKU thuộc mình rồi gửi. Nhân viên có quyền đơn bán tại kho vào **Duyệt yêu cầu xuất hàng của khách** để duyệt tạo SO hoặc từ chối kèm lý do. Portal hiển thị trạng thái và liên kết SO sau duyệt.

**Kết quả.** Chủ hàng truy được tiến độ SO và hóa đơn đã phát hành của mình.

**Đối chiếu.** `api/routes/portal/portal_orders.py`, `portal_billing.py`.

## UC-31 — Cấp token và tiếp nhận dữ liệu tích hợp

**Tác nhân và điểm vào.** Quản trị tích hợp và ERP/đối tác.

**Tiền điều kiện.** Có kết nối, scope, nguồn gửi, quy tắc mapping và chủ hàng nếu dùng token ràng buộc khách.

**Luồng chính**

1. Tạo token phù hợp và bàn giao qua kênh quản lý bí mật.
2. Gửi dữ liệu đến endpoint đúng hợp đồng API.
3. Xem Inbound Activity và kiểm bản ghi nghiệp vụ; xoay hoặc thu hồi token khi cần.

**Ngoại lệ và quy tắc.** Scope sai, nguồn không được cấp, tranh chấp phiên bản hoặc khóa gửi lặp được xử lý theo endpoint. Token gắn khách chịu giới hạn dữ liệu/chức năng.

**Kết quả.** Giao dịch được tiếp nhận và truy được theo nguồn, hoặc có phản hồi để sửa.

**Đối chiếu.** [ERP Integration](../erp-integration.md), [Customer API](../customer-api.md).

## UC-32 — Đồng bộ connector và xử lý POS/Dockd

**Tác nhân và điểm vào.** Quản trị tích hợp, connector hoặc hệ thống POS/Dockd.

**Tiền điều kiện.** Đã cấu hình connection và tiến trình nền tương ứng, cấp đúng thông tin xác thực.

**Luồng chính**

1. Cấu hình connector và thử kết nối.
2. Chạy đồng bộ hỗ trợ hoặc gửi giao dịch đối tác theo API.
3. Đối chiếu trạng thái đồng bộ, chứng từ POS hoặc kết quả Dockd với dữ liệu nghiệp vụ.

**Ngoại lệ và quy tắc.** Kết nối mất, dữ liệu sai hoặc lần gửi lặp cần theo dõi trạng thái trước khi chạy lại. Quy tắc số dư của POS/Dockd theo hợp đồng từng endpoint.

**Kết quả.** Tiến độ đồng bộ và chứng từ/biến động do đối tác tạo có thể đối soát.

**Đối chiếu.** [Connectors](../connectors.md), `api/routes/admin/admin_pos.py`, `api/routes/dockd.py`.

## UC-33 — Nhận sự kiện, webhook và cảnh báo

**Tác nhân và điểm vào.** Quản trị tích hợp và hệ thống nhận; điều hành theo dõi Channels/Notifications.

**Tiền điều kiện.** Có scope, nhóm đọc hoặc đăng ký webhook, đích nhận và dispatcher khi áp dụng.

**Luồng chính**

1. Đăng ký consumer group/webhook và lọc loại sự kiện.
2. Đọc event hoặc snapshot theo API, hoặc xác nhận sự kiện được gửi.
3. Kiểm trạng thái giao, thống kê và DLQ.
4. Xử lý lỗi đích, replay có kiểm soát hoặc thử kênh thông báo.

**Ngoại lệ và quy tắc.** Theo dõi checkpoint và xử lý trùng an toàn ở phía nhận. Lỗi giao nhận có lịch thử lại/dừng theo chính sách. Đối chiếu tồn khả dụng theo cấu hình kênh riêng.

**Kết quả.** Hệ thống nhận đồng bộ được hoặc operator xác định được bản tin lỗi và lịch sử xử lý.

**Đối chiếu.** [API Reference](../api-reference.md), [ERP Integration](../erp-integration.md), `admin_webhooks.py`.

## UC-34 — Dùng trợ lý và gợi ý nghiệp vụ

**Tác nhân và điểm vào.** Nhân viên được cấp quyền Assistant hoặc màn hình có AI.

**Tiền điều kiện.** AI được bật theo cấu hình tương ứng, người dùng có quyền dữ liệu nguồn.

**Luồng chính**

1. Chọn truy vấn nhanh hoặc hỏi ở chế độ LLM khi có.
2. Xem bảng hoặc gợi ý bổ sung hàng, HSD, kiểm kê, putaway, backorder tại màn hình hỗ trợ.
3. Đối chiếu và thực hiện nghiệp vụ bằng chức năng của màn hình đó, gửi phản hồi nếu cần.

**Ngoại lệ và quy tắc.** Có chế độ dựa trên quy tắc hoặc fallback tùy loại gợi ý. Hết hạn mức, thiếu quyền hoặc lỗi provider trả trạng thái thân thiện. Kết quả hỗ trợ quyết định.

**Kết quả.** Người dùng nhận được gợi ý trong phạm vi quyền; thao tác ghi tồn vẫn qua use case nghiệp vụ.

**Đối chiếu.** [AI Assistant](../ai-assistant.md), [AI Suggestions](../ai-suggestions.md).

## UC-35 — Yêu cầu và cấp môi trường doanh nghiệp

**Tác nhân và điểm vào.** Operator nhập yêu cầu, Ops cấp tài nguyên, Admin doanh nghiệp nhận bàn giao.

**Tiền điều kiện.** Có quyền console và cấu hình host cấp DB; mã doanh nghiệp, gói và ngày gia hạn hợp lệ.

**Luồng chính**

1. Đặt yêu cầu trên Môi trường doanh nghiệp.
2. Ops chạy CLI cấp DB và Admin riêng, khởi động API.
3. Admin nhận tài khoản và đổi mật khẩu.
4. Ops xác minh đúng tenant, gói và hạn mức rồi đánh dấu sẵn sàng.

**Ngoại lệ và quy tắc.** Gửi lại cùng dữ liệu trả kết quả cũ; mã trùng với dữ liệu khác bị xung đột. CLI kiểm tài nguyên hiện hữu và quyền host.

**Kết quả.** Có hồ sơ, thuê bao ban đầu và môi trường đã xác minh theo quy trình.

**Đối chiếu.** [Onboarding SaaS](../saas-onboarding.md).

## UC-36 — Khởi tạo kho và thay đổi gói

**Tác nhân và điểm vào.** Admin tenant dùng Tổng quan dịch vụ, operator/Ops quản lý thay đổi gói.

**Tiền điều kiện.** Tenant đã được cấp; gói hiện hành và thông tin hạn mức xác minh được.

**Luồng chính**

1. Admin hoàn tất các bước thiết lập kho đầu tiên.
2. Operator đặt hoặc hủy yêu cầu đổi gói khi đủ điều kiện.
3. Ops áp thay đổi theo quy trình và kiểm gói, quyền ghi tính năng, số kho thực tế.

**Ngoại lệ và quy tắc.** Kiểm quota trước khi tạo kho hoặc chuyển gói. Nếu runtime và sổ lệch, xử lý và xác minh lại trước khi bàn giao.

**Kết quả.** Tenant có kho theo cấu hình và gói thực thi đã xác minh.

**Đối chiếu.** [Thiết lập kho SaaS](../saas-warehouse-setup.md), `api/services/saas_plans.py`, `scripts/start-wms-pilot.py`.

## UC-37 — Gia hạn thuê bao và đối soát thanh toán

**Tác nhân và điểm vào.** Operator tại Thuê bao, người thanh toán và payOS nếu đã cấu hình.

**Tiền điều kiện.** Có kỳ thuê bao, chính sách phí/chiết khấu và cấu hình nhà cung cấp khi tạo link.

**Luồng chính**

1. Chọn phí cố định hoặc tính theo doanh thu, lấy báo cáo tháng đã kết thúc hoặc nhập số đối soát/căn cứ.
2. Kiểm phí và chiết khấu, tạo yêu cầu thanh toán.
3. Đối soát kết quả và ghi nhận gia hạn theo trạng thái.

**Ngoại lệ và quy tắc.** Kỳ doanh thu thiếu chứng từ cần đối soát thủ công, số thay đổi cần tải lại. Yêu cầu chờ hoặc đã thu được bảo vệ khỏi ghi nhận trùng theo quy tắc. Job nhắc gia hạn phụ thuộc lịch/config.

**Kết quả.** Lưu yêu cầu với căn cứ tính phí, trạng thái thanh toán và thông tin kỳ gia hạn.

**Đối chiếu.** [Giá thuê bao](../saas-renewal-pricing.md), [Chiết khấu](../saas-discounts.md).

## UC-38 — Giám sát tenant, sao lưu và phục hồi

**Tác nhân và điểm vào.** Ops và operator.

**Tiền điều kiện.** Tenant có hồ sơ cấp phát; Ops có quyền kiểm tra, sao lưu và môi trường phục hồi kiểm chứng.

**Luồng chính**

1. Kiểm phiên bản, kết nối DB, gói và hạn mức thực tế.
2. Chạy sao lưu, xác minh gói/mốc phục hồi và ghi tham chiếu vào sổ.
3. Khi diễn tập phục hồi, khôi phục ở môi trường đích phù hợp rồi kiểm schema, tenant và nghiệp vụ mẫu.

**Ngoại lệ và quy tắc.** Phân biệt lỗi kết nối, sai định danh, lệch gói, mốc sao lưu thiếu/cũ. Phục hồi đối soát theo runbook trước khi cho dùng.

**Kết quả.** Có bằng chứng kiểm runtime và mốc sao lưu đã kiểm chứng.

**Đối chiếu.** [Onboarding SaaS](../saas-onboarding.md), [Backup & Restore](../tp-flow-pilot-backup-restore.md).

## UC-39 — Cài đặt và truy vết vận hành

**Tác nhân và điểm vào.** Admin hoặc người được cấp Settings/Audit Log; Ops theo dõi worker.

**Tiền điều kiện.** Có quyền trang và phạm vi phù hợp, có mã chứng từ/thời gian khi điều tra.

**Luồng chính**

1. Dùng Settings để xem/chỉnh cấu hình có hỗ trợ.
2. Tra nhật ký theo bộ lọc, thời điểm, thao tác và đối tượng.
3. Với nghiệp vụ chạy nền, kiểm dịch vụ theo lịch và đối chiếu bằng chứng giao dịch.

**Ngoại lệ và quy tắc.** Nhật ký phụ thuộc hành động có audit. Lỗi ở worker, kết nối đích hoặc dữ liệu cần đối chiếu trạng thái nguồn trước khi thử lại.

**Kết quả.** Truy được thao tác/cấu hình hoặc xác định được bước cần xử lý thêm.

**Đối chiếu.** [Audit Log](../audit-log.md), [Admin Panel](../admin-panel.md), [Deployment](../deployment.md).

## Tài liệu kỹ thuật gốc

[ERP](../erp-integration.md) · [Customer API](../customer-api.md) · [Pilot](../tp-flow-pilot-handover.md) · [Ma trận hai tenant](../tp-flow-two-tenant-test-matrix.md).
