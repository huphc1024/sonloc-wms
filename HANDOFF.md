# Bàn giao TP Flow WMS → SaaS

## Trạng thái hiện tại · 16/12/2026

**Pilot Alpha/Beta đang chờ duyệt mở.** `D:/workspace/phuoc/WMS/tp-flow-main` là worktree tiếp tục phát triển. Các thay đổi SaaS, bán hàng và email đã được commit cục bộ trên `main` sau baseline `37f385c`, theo các commit `fe2bb95`, `4f88dbe` và `9013c19`. Bản sửa build Admin cho Compose ở `95e3555`. Giao diện ở `D:/workspace/phuoc/WMS/sentry-wms` đã được commit tại `3f38c3a` trên nhánh `chore/rebrand-sonloc`. Kết quả kiểm thử tổng hợp nằm trong `outputs/` của worktree này. Phần lịch sử cuối tệp ghi lại các mốc cũ và số liệu theo từng lượt kiểm tra.

### Chức năng đã hoàn thành và phạm vi xác minh

| Hạng mục | Kết quả |
| --- | --- |
| Admin TP Flow | Theme xanh dương nhạt, logo, hiệu ứng nút/menu và nút **Hoàn tất phiên** trong chi tiết xe vào nhánh pilot tại `451d742`. Commit này đã có trong lịch sử `main`/`fork/main`. Build, lint mục tiêu và 38 kiểm thử theme đã đạt trên checkout pilot. |
| TP-010 / M06 | PASS 4/4 trên Chrome với hostname pilot local ở `37f385c`. Đã kiểm TLS, cookie theo host và từ chối JWT chéo tenant. CA tạm đã gỡ sau lượt thử. |
| TP-010 / M20 | Webhook E2E PASS trên hai tenant tổng hợp ở `37f385c`. Alpha trả 503 rồi 204, Beta trả 204. Kiểm chữ ký, ID sự kiện khi thử lại và Redis/pubsub riêng. Hai đích HTTPS tunnel phục vụ lượt nghiệm thu. |
| TP-010 / M22 | PASS 4/4 khi chạy lại Alpha/Beta với quota hai kho. Quản lý kho đúng phạm vi giải phóng hàng cách ly, kho đích xác nhận nhận đủ và yêu cầu lặp không cộng tồn lần hai. Kho thứ ba bị chặn. |
| TP-011 | SaaS operator gán WMS Kho, launcher đồng bộ gói/quota từ sổ thuê bao sang tenant. Alpha/Beta local đã xác minh quota hai kho. Compose đã kiểm cấu hình hợp nhất và có `--verify-plan` để đối chiếu quyền runtime. |
| TP-009 / TP-022 | Diễn tập backup, restore và rollback trên hai PostgreSQL 18.4 tổng hợp. Đã phục hồi SQLite thuê bao local. Baseline `wms-pilot-fresh-pg18` đạt trên DB trống. Kiểm tra hai bản sao Alpha/Beta ở `37f385c` giữ lịch sử schema và xác nhận profile fresh từ chối DB hiện hữu. |
| TP-014 / TP-018 | Đã chốt và đối soát bộ CSV tổng hợp, tạo tài khoản mẫu Alpha/Beta theo vai trò. Chi tiết kho, chủ hàng, chứng từ và danh sách tài khoản nằm trong [phiếu bàn giao pilot](../tp-flow-main/docs/tp-flow-pilot-handover.md#tp-018--bộ-dữ-liệu-mẫu-và-tài-khoản-alphabeta-local). |
| Vòng đời thuê bao | Bản cục bộ có ngày gia hạn, ân hạn, tự chuyển chỉ đọc khi hết ân hạn, kết thúc và kích hoạt lại. Đã kiểm tra trên bản sao pilot. |
| Chiết khấu trên SO | Admin cấu hình phần trăm theo nhóm và từng khách, áp vào SO tạo thủ công và hiển thị chi tiết trên Portal. Đã chạy thử trên bản sao Alpha/Beta. |
| CSV SO có chủ Portal | Bản cục bộ nhận `customer_code`, kiểm tra SKU theo chủ/kho và giới hạn Portal theo chủ đã gán. |
| Nhắc gia hạn | Đã có job cho Alpha/Beta và template TP Flow xanh nhạt, HTML kèm bản văn bản. Mẫu **văn bản từ phiên bản trước** đã được Gmail chấp nhận gửi tới địa chỉ thử đã cấu hình. Mẫu HTML mới đã xem trên Chrome desktop/mobile và chế độ tối. Khi chuẩn bị bàn giao, chạy lại `python -m pytest -q scripts/tests/test_renewal_reminders.py` đạt **4/4**. |

### Kiểm tra tiếp theo trên ứng viên cục bộ

- **TP-022.** Migration `098` và `099` đạt trên hai bản phục hồi Alpha/Beta tổng hợp của TP-009, PostgreSQL 18.4. Đã đối soát dữ liệu cũ, sequence, schema chiết khấu với bản dựng mới, chạy lại hai migration và khôi phục backup trước nâng cấp. Lượt này dùng `psql` trên cluster thử, theo thứ tự `098` rồi `099`. [Bằng chứng](outputs/tmp/tp022-098-099/evidence.json)
- **TP-011.** Compose 2.40.3 hợp nhất đúng gói WMS Kho, hạn mức hai kho, chính sách thuê bao và bộ cổng loopback riêng cho từng tenant. Podman 6.0.2 có CLI nhưng chưa có máy ảo Linux. Windows báo WSL và Hyper-V chưa bật, ảo hóa firmware tắt và không có socket Docker Engine. Kiểm runtime bằng `--verify-plan` cần một host có daemon. [Bằng chứng cấu hình](outputs/tmp/tp011-compose-candidate/compose-config-evidence.json)
- **Build frontend cho Compose.** `95e3555` bổ sung các mục `@emnapi` còn thiếu trong lockfile và dùng Node 22 cho Admin builder. Đã kiểm `npm ci` sạch, build Admin và 6 ca import CSV trên Windows với Node 22, cùng kiểm tra phân giải npm cho Linux x64/musl. Portal cài mới và build đạt với Node 20. Bộ kiểm thử launcher và email đạt 25/25.
- **Email.** Người dùng xác nhận đã gửi mail. Task Scheduler đã bật `TP Flow - Alpha Beta Renewal Reminders` lúc 09:00 mỗi ngày theo `SE Asia Standard Time`. Task ở trạng thái Ready, với lần chạy đầu 09:00 ngày 17/12/2026. Tác vụ chạy bằng tài khoản Windows đang đăng nhập. Script đăng ký chọn một đường dẫn Python khi Windows có nhiều mục `python.exe`.
- **Giao diện.** Mười tệp giao diện cục bộ ở `sentry-wms` trùng commit `451d742`, gồm cả logo SVG.
- **Hồi quy ứng viên.** API đạt 43 ca, gồm chiết khấu, SO CSV, thuê bao và Portal theo chủ. Launcher, email và migration đạt 43 ca. Admin CSV đạt 6 ca. Build Admin/Portal đạt. Lint Portal đạt và các tệp Admin đã sửa không phát sinh lỗi lint so với `37f385c`. Manifest Git khớp snapshot và 92 migration.

- **TP-010 / M08–M09.** Cả hai ca đạt trên Chrome với hai tenant tổng hợp, build từ ứng viên cục bộ sau `37f385c`. M08 xác nhận dữ liệu và phân trang theo chủ hàng, đối chứng 404 và thu/cấp lại quyền tồn kho. M09 xác nhận Admin tạo SO đúng chủ, Portal chỉ đọc, giá tiền hiện ở chi tiết và yêu cầu POST bị chặn với 403 mà không tăng số đơn, số dòng hay lượng giữ chỗ. Kiểm thử Portal đạt 27/27. [Bằng chứng](outputs/tmp/tp010-m08-m09-candidate/evidence.json)
- **TP-010 / M22.** Test Lead xác nhận **PASS** độc lập cho bản sửa hiển thị mã kho, đã commit cục bộ tại `2f96a0d`. Tài khoản chỉ có quyền Phiếu chuyển kho thấy mã kho nguồn và đích trong danh sách và chi tiết trên Chrome dù API danh mục kho trả 403. Kho nguồn bị từ chối nhận, kho đích đóng phiếu đúng một lần và thao tác lặp giữ nguyên tồn. Build Admin và 23/23 kiểm thử PostgreSQL tổng hợp đạt. Task `task_4d73abfe5310`, dispatch `ctx_76149fce07f0`. [Báo cáo Test Lead](outputs/tmp/m22-acceptance-task_4d73abfe5310/report.md)

### File trong các commit ứng viên

Đường dẫn dưới đây tính từ `tp-flow-main`. File ghi **mới** được thêm trong đợt này.

| Khu vực | File |
| --- | --- |
| `admin/src/` | `components/SalesOrderModal.jsx`, `i18n/messages/customers.js`, `i18n/messages/imports.js`, `i18n/messages/salesOrders.js`, `pages/Customers.jsx`, `pages/Imports.jsx`, `pages/SalesOrders.jsx`, `pages/Subscriptions.jsx`, `test/imports.test.jsx` |
| `api/` · ứng dụng và route | `app.py`, `routes/admin/admin_customers.py`, `routes/admin/admin_items.py`, `routes/admin/admin_orders.py`, `routes/admin/admin_subscriptions.py`, `routes/portal/portal_orders.py` |
| `api/` · schema, dịch vụ, test và template | `schemas/csv_import.py`, `schemas/customers.py`, `schemas/sales_orders.py`, `services/saas_plans.py`, `services/saas_subscriptions.py`, `services/subscription_lifecycle.py` **mới**, `tests/test_saas_tenant_environments.py`, `tests/test_so_address_csv_import.py`, `tests/test_customer_discounts.py` **mới**, `templates/renewal_reminder_email.html` **mới** |
| `db/` | `schema.sql`, `schema_manifest.json`, `migrations/098_customer_discounts.sql` **mới**, `migrations/099_sales_order_discount_snapshot.sql` **mới** |
| `portal/src/` | `i18n/messages/orders.js`, `pages/OrderDetail.jsx` |
| `scripts/` | `start-wms-pilot.py`, `tests/test_wms_pilot_entitlements.py`, `send-renewal-reminders.py` **mới**, `register-renewal-reminders.ps1` **mới**, `tests/test_renewal_reminders.py` **mới** |
| `docs/` | `ke-hoach-saas-logistics.md`, `templates/import-sales-orders.csv`, `tp-flow-pilot-backup-restore.md`, `tp-flow-pilot-handover.md`, `tp-flow-two-tenant-test-matrix.md` |

Ở `sentry-wms`, commit `3f38c3a` chứa mười tệp giao diện trùng với `451d742` trên `main`. Worktree này cũng lưu `HANDOFF.md`. Thư mục bằng chứng `outputs/` nằm ngoài Git.

### Quyết định kỹ thuật

- Alpha/Beta dùng chung mã Admin/API/Portal. Hostname, DB và cấu hình xác thực tách theo tenant. Role và phạm vi kho/chủ hàng quyết định quyền nghiệp vụ. Portal chỉ xem đơn theo chủ hàng.
- WMS Kho lấy quyền và quota từ SQLite vận hành khi launcher khởi động. Compose nhận quyền theo project `wms-<tenant>`, SQLite nằm ngoài container. `--verify-plan` dùng xác thực Admin tenant để đọc quyền runtime.
- M22 tách quyền giải phóng hàng cách ly của Quản lý kho và thao tác xác nhận tại kho đích. Luồng hiện tại ghi tồn Staging tại kho đích khi duyệt ở nguồn. Xác nhận tại kho đích đóng phiếu và ghi nhật ký một lần.
- Chiết khấu của từng khách ưu tiên hơn nhóm, kể cả giá trị `0%`. SO lưu phần trăm và số tiền chiết khấu tại thời điểm tạo. CSV dùng mã khách đang hoạt động để gán chủ cho đơn mới. Đơn cũ chưa có chủ giữ phạm vi cũ khi nhập bổ sung dòng.
- Bootstrap PostgreSQL 18 trống dùng profile `wms-pilot-fresh-pg18` và ledger snapshot. DB hiện hữu đi theo đường migration và ledger của chính DB đó.
- Job nhắc vào cửa sổ bảy ngày trước hạn và vào ngày đến hạn. SQLite lưu trạng thái gửi theo tenant và mốc nhắc để tránh gửi trùng. Trạng thái chưa xác định kết quả cần đối soát trước khi gửi lại. `--test-send alpha|beta` gửi một thư gắn `[MẪU]` và bỏ qua sổ gửi thật. Template dùng bảng, CSS nội tuyến, kèm bản văn bản và CTA trả lời địa chỉ gửi.

### Việc chưa giải quyết và cách nối phiên

1. **Lịch nhắc gia hạn.** Kiểm tra ngày 21/12/2026 cho thấy lần chạy gần nhất lúc 09:08:33, mã thoát `0` và 0 lượt bị lỡ. Lịch kế tiếp tại thời điểm kiểm tra là 09:00 ngày 22/12/2026, giờ Việt Nam. Kiểm tra chỉ đọc xác nhận Alpha và Beta ngoài cửa sổ nhắc vì ngày gia hạn là 16/12/2026. Sổ nhắc không có cập nhật nào cho hai tenant ngày 21/12. Task dùng sổ `D:/wms-operator/subscriptions.sqlite3` và cấu hình SMTP riêng `D:/wms-operator/renewal-mail.env`.
2. **TP-022 · Nâng cấp và khôi phục.** Ứng viên `7b3d499` đã qua chuỗi migration `098`–`102` trên hai bản phục hồi Alpha/Beta tổng hợp, PostgreSQL 18.4. Mỗi tenant giữ dữ liệu cũ của 79 bảng và trạng thái 63 sequence. Cấu trúc mới khớp bản cài sạch, chạy lại không đổi dữ liệu, và phục hồi backup về DB riêng tái lập baseline. Xác nhận phương thức chạy với Ops. Nếu DB đích khác baseline đã thử hoặc dùng PostgreSQL 16, diễn tập lại trên bản sao tương ứng. [Bằng chứng TP-022](outputs/tmp/tp022-098-102/evidence.json) · [Kiểm tra chế độ nhận chuyển kho](outputs/tmp/tp022-098-102/legacy-transfer-evidence.json)
3. **Gói và quyền.** Tạm hoãn Docker Compose theo yêu cầu. Khi tiếp tục, chạy container thật rồi đối chiếu từng tenant bằng `--verify-plan`. Đã triển khai đổi/hạ gói ở `c38cfec`, gồm Kho + Vận tải mặc định hai kho, lên lịch/hủy lịch trong Admin, kiểm hạn mức và chuyến chưa chốt trước khi áp, và xác minh đồng bộ qua launcher local. 61 ca backend/launcher, 22 ca Admin, build và diễn tập CLI với PostgreSQL tổng hợp đều đạt. Lượt ngày 21/12 xác minh trên Alpha/Beta tổng hợp với API chạy thật. Alpha hạ từ hai xuống một kho sau khi qua kiểm tra số kho và chuyến chưa chốt, giữ tra cứu/CSV và chặn ghi vận tải. Beta đổi từ một lên hai kho và tạo được kho thứ hai. Mỗi tenant có đúng một mục lịch sử, trạng thái đã xác minh, và runtime thử đã dừng. Chưa áp dụng lên tenant vận hành. [Bằng chứng Alpha/Beta](outputs/tmp/saas-plan-alpha-beta-verified/evidence.json) · [Lượt chạy lại trên bộ dữ liệu mới](outputs/tmp/saas-plan-alpha-beta-retry-94aba3db/evidence.json) [Hướng dẫn đổi/hạ gói](../tp-flow-main/docs/ke-hoach-saas-logistics.md#đổi-gói-và-giảm-hạn-mức-kho)
4. **Quyết định mở pilot · Chờ duyệt.** Đã lập phiếu ký và chạy lại M08–M09 trên ứng viên `5788bd8`. Build Admin/Portal đạt, Chrome và PostgreSQL tổng hợp đạt 4/4 ca trên Alpha/Beta. Chủ nghiệp vụ chốt phạm vi, dữ liệu và tài khoản. Ops xác nhận môi trường đích, đầu mối hỗ trợ và đường nâng cấp. Chủ hệ thống duyệt RPO/RTO và lịch sao lưu. Test Lead và Ops ký bằng chứng để PM quyết định GO/NO-GO. [Phiếu quyết định](../tp-flow-main/docs/tp-flow-pilot-handover.md#phiếu-quyết-định-mở-pilot--18122026) · [Bằng chứng M08–M09](outputs/tmp/pilot-gate-5788bd8/evidence.json)
5. **Phạm vi mở rộng.** M22 nhận chuyển kho từng phần đã nghiệm thu và commit cục bộ tại `7b26553`. Alpha cài mới và Beta nâng cấp qua migration `100` đạt 8 ca tích hợp và 31 kiểm thử PostgreSQL mục tiêu. Snapshot và 93 migration khớp manifest. Ba sự kiện xuất giao, nhận từng đợt và đóng phiếu đã triển khai cục bộ tại `011c83b`. Lọc theo kho đích và chọn loại sự kiện theo nhu cầu tích hợp. Luồng cũ giữ `inventorytransfer.completed/1`. 73 kiểm thử mục tiêu đạt trên PostgreSQL 18.4, gồm phạm vi kho khi polling, chống lặp, rollback và đối soát chênh lệch. Đã kiểm bổ sung bộ lọc webhook trên dispatcher và PostgreSQL thử với transport mô phỏng. Bộ lọc theo kho đích và UUID phiếu trả đúng xuất, nhận hai đợt và đóng; chế độ chỉ đối soát trả một sự kiện đóng. [Bằng chứng bộ lọc webhook](outputs/tmp/m22-webhook-filter-a929b45b/evidence.json) [Hợp đồng sự kiện](../tp-flow-main/docs/transfer-orders.md#event-contract-for-partial-transfers) · [Kiểm thử](outputs/tmp/m22-events/pytest-verified.log) · [Báo cáo Test Lead](outputs/tmp/m22-partial-receipt/qa-task_ad8a7f841f84/report.md)
6. **Phân loại hàng hoàn RMA.** Đã nghiệm thu và commit cục bộ tại `d5a400b`. Alpha cài mới và Beta nâng cấp qua migration `101` đạt 5 ca tích hợp và 7 kiểm thử PostgreSQL mục tiêu. Một lần lưu chia hàng đạt vào Staging và phần còn lại vào Cách ly, giữ quyền giải phóng hiện có. Chống ghi lặp yêu cầu khóa UUID. Manifest Git khớp snapshot và 94 migration. Áp migration `101` trước khi đưa API mới lên DB hiện hữu. [Báo cáo Test Lead](outputs/tmp/rma-classification/qa-task_8e9cd67c21ac/report.md)

7. **Tự phục vụ SaaS.** Màn Tổng quan dịch vụ cho Admin doanh nghiệp đã nghiệm thu và commit cục bộ tại `ff08cf8`. Test Lead đạt 8/8 ca tích hợp Chrome và PostgreSQL tổng hợp, gồm Alpha đang hoạt động, Beta chỉ đọc, quota, quyền operator và `system-info`. Admin đạt build và 8/8 kiểm thử giao diện. Backend đạt 31/31 kiểm thử. Dùng schema hiện hành. [Hợp đồng triển khai](outputs/tmp/saas-self-service/contract.md) · [Báo cáo Test Lead](outputs/tmp/saas-self-service/qa-task_3fe4d1a9ccf5/report.md)

8. **Thanh toán tự động thuê bao.** Đã nghiệm thu với payOS mô phỏng và commit cục bộ tại `0122593`. Operator tạo link gia hạn trong màn Thuê bao. API đối soát, ghi nhận ngày hạn vào sổ, rồi tenant đồng bộ qua launcher hiện hành. Test Lead xác nhận 4 ca tích hợp và 3 kiểm thử mục tiêu đạt, gồm quyền operator, chống ghi lặp, đối soát khi mất webhook và giữ hồ sơ chờ khi thiếu bằng chứng VND. Admin build và 20/20 kiểm thử đạt. Backend API và SQLite đạt 30/30 kiểm thử qua transport giả. Tính năng mặc định tắt. Runbook nghiệm thu thực tế và đối soát đã commit tại `6ea6d3a`. Chạy lại trên ứng viên hiện tại đạt 30/30 ca API và 20/20 ca Admin. Lượt kết nối payOS thật còn chờ kênh thanh toán và giao dịch thử được duyệt. [Runbook](../tp-flow-main/docs/runbooks/saas-renewal-payos.md) · [Báo cáo Test Lead](outputs/tmp/saas-auto-payment/qa-task_2bb196d7f260/report.md) · [Báo cáo backend](outputs/tmp/saas-auto-payment/backend-report.md)

9. **Chuyến giao hàng và chốt cước.** Đã nghiệm thu tổng hợp và commit cục bộ tại `7b3d499`. Test Lead đạt 3 ca tích hợp và 2 kiểm thử mục tiêu trên Alpha cài mới và Beta nâng cấp. Đã kiểm SO xuất qua WMS, giao 8 rồi 2 kiện có POD, quyền kho/Billing, chốt riêng cước thu/trả đúng một lần, xuất CSV và tranh chấp đồng thời. Manifest Git khớp snapshot và 95 migration. Tính năng mặc định tắt. Áp migration `102` trước khi bật `WMS_DELIVERY_TRIPS_ENABLED=1` cho tenant. Đã thêm mẫu POD, bảng giá theo tuyến và bảng kê chốt cước với dữ liệu giả tại `d0b56db`. Đã đối chiếu lượt giao 8 + 2, payload với schema API, số cước và tiêu đề CSV với bản xuất Admin đã nghiệm thu. Mẫu POD A4 đã tích hợp nút in trong chi tiết chuyến tại `552e002`. Có phiếu chuẩn bị lượt kế tiếp và in lại từng lượt đã ghi. Chrome kiểm bản in một trang, 9 ca Admin và build đạt. Còn đối chiếu với chứng từ và bảng giá khách thật. [Bộ mẫu](../tp-flow-main/docs/templates/delivery-trip-samples.md) · [Báo cáo Test Lead](outputs/tmp/delivery-trip-settlement/qa-task_c8f3cf3a15d2/report.md)

10. **Cấp khách mới từ console operator.** Đã triển khai tại `4608566`. Operator tạo môi trường dự kiến và thuê bao trong cùng giao dịch, chọn gói và ngày gia hạn. CLI trên host Ops cấp DB và Admin, rồi xác minh tenant, gói và quota sau khi Admin đổi mật khẩu. 32 ca API đạt, build Admin đạt, diễn tập cấp một tenant tổng hợp trên PostgreSQL và Flask thật đạt, gồm gửi lại, cấp lại và xác minh lặp. Chưa cấp môi trường khách thật. [Đặc tả và cách chạy](../tp-flow-main/docs/saas-onboarding.md)

11. **Khách tự thiết lập kho đầu tiên.** Đã triển khai tại `954860e` trong Tổng quan dịch vụ của Admin tenant. Dẫn đến các màn tạo kho, khu/ô, mã hàng, cấp quyền nhân viên tùy chọn và tạo chứng từ đầu tiên. Tiến độ đọc dữ liệu của tenant, gắn với kho hoạt động đầu tiên và cập nhật khi quay lại trang hoặc bấm cập nhật. Thuê bao chỉ đọc xem được tiến độ. 11 ca PostgreSQL, 9 ca Admin và build đạt. [Đặc tả thiết lập kho](../tp-flow-main/docs/saas-warehouse-setup.md)

## Lịch sử các lượt bàn giao

Cập nhật ngày 14/12/2026 (giờ Việt Nam). Phạm vi hiện tại là pilot WMS dùng dữ liệu giả. Thương hiệu **TP Flow** dùng tagline **“Khớp từng chuyến, chốt cước nhanh.”** Pilot ứng dụng vẫn **chưa được duyệt**.

### Source và các file thay đổi

Checkout chính `D:/workspace/phuoc/WMS/sentry-wms` ở nhánh `chore/rebrand-sonloc`, baseline `39a2f4e5712ad21c695b1774a1efcd0ff00168f4`. Lúc bàn giao, nhánh đi trước tracking ref cục bộ một commit. Các commit của đội nằm trên nhánh/worktree riêng như bảng dưới. Thư mục `outputs/` chưa được Git theo dõi và chứa Excel cùng bằng chứng thử nghiệm.

| Phạm vi | Commit hoặc nhánh | File chính |
| --- | --- | --- |
| TP-006 · Mốc source, rebrand, Admin và pilot | `39a2f4e` · `chore/rebrand-sonloc` | `README.md`, `mkdocs.yml`, `admin/src/brand.js`, `portal/src/brand.js`, `mobile/src/brand.js`, `mobile/app.json`, các màn đăng nhập, `admin/src/App.jsx`, `admin/src/components/Sidebar.jsx`, `admin/src/pages/VehicleMovements.jsx`, `admin/src/demo/`, `admin/demo.html`, `docker-compose.pilot.yml`, `scripts/provision-wms-pilot.py`, `scripts/start-wms-pilot.py` |
| TP-002/013 · Danh mục môi trường, thuê bao và giới hạn gói Kho | `39a2f4e` | `admin/src/pages/TenantEnvironments.jsx`, `admin/src/pages/Subscriptions.jsx`, `api/app.py`, `api/routes/admin/admin_subscriptions.py`, `api/routes/admin/admin_warehouse.py`, `api/services/saas_subscriptions.py`, `api/templates/saas_operator.html`, `scripts/wms-saas-operator.py` |
| Phân tích và kế hoạch SaaS | `39a2f4e` | `docs/phan-tich-hien-trang-va-migration-saas-tp-flow.md`, `docs/ke-hoach-saas-logistics.md`, `docs/ke-hoach-admin-tp-flow.md`, `docs/luong-van-hanh-logistics.html` |
| TP-021 · Xác thực dữ liệu Admin SaaS | `91a3d57` · `codex/tp-021-validation` | `api/routes/admin/admin_subscriptions.py`, `api/tests/test_saas_tenant_environments.py` |
| TP-007 · Manifest schema | `e3da260` · `codex/tp-007-schema-manifest` | `db/schema_manifest.json`, `db/schema_manifest.py`, `db/tests/test_schema_manifest.py` |
| TP-008 · Runner và sổ migration | `e730782` · `codex/tp-008-migration-ledger` | `db/migration_runner.py`, `db/migration_runner.md`, `db/tests/test_migration_runner.py` |
| TP-009/010 · Runbook và ma trận nghiệm thu | `3274446` · `codex/tp-009-backup-restore`; `b7c6c01` · `PhuocLH/codex/tp-010-two-tenant-test-matrix` | `docs/tp-flow-pilot-backup-restore.md`, `docs/tp-flow-two-tenant-test-matrix.md` |
| TP-025/026 · Hủy đơn, hủy wave và Portal chỉ đọc | `8e26f4d` · `codex/tp-025-cancel-portal`; `532ee84` · `codex/tp-026-wave-cancel` | `api/services/sales_order_service.py`, `api/routes/admin/admin_orders.py`, `api/routes/portal/portal_orders.py`, `api/tests/test_cancel_sales_order_service.py`, `api/tests/test_portal_api.py`, `admin/src/pages/SalesOrders.jsx`, `portal/src/App.jsx`, `portal/src/pages/Orders.jsx`, `portal/src/pages/NewOrder.jsx`, `docs/api/portal-openapi.yaml` |

`git show --name-status --format=short <commit>` liệt kê toàn bộ file của từng commit. Revision app dùng cho lượt TP-010 mới nhất là `532ee84709963d4887a7faf0d4c0f1e8f91c9e24`, kế thừa TP-025 và TP-008. Nó khác HEAD ở checkout chính; kiểm tra lịch sử nhánh khi chuẩn bị tích hợp.

### Chức năng và kiểm chứng đã hoàn thành

- Rebrand Admin, Portal và Mobile sang TP Flow. Admin giữ màu cũ, dùng bố cục danh sách và chi tiết cho màn Xe ra vào. Demo đối soát có tìm, lọc, xử lý chênh lệch, chốt thử và xuất CSV với dữ liệu mẫu.
- Có danh mục doanh nghiệp/môi trường do operator quản lý, lịch sử và revision chống ghi đè; có ngày gia hạn và trạng thái thanh toán thủ công, tìm/lọc theo mã, kỳ hạn và trạng thái. TP-021 được Test Lead xác nhận 10/10 trên Flask/SQLite giả. Tìm/lọc đã được kiểm tra trên trình duyệt với API mô phỏng.
- Manifest ghi 1 snapshot và 90 migration; 4 test đạt. Runner dùng sổ migration, khóa chạy song song, kiểm tra drift/checksum, hỗ trợ dry-run và rollback. TP-008 được nghiệm thu độc lập 6/6 trên PostgreSQL 18.4 cách ly.
- TP-009 đã diễn tập backup/restore trên dữ liệu giả. TP-023 đã dựng và restore hai DB PostgreSQL 18.4 cách ly trên ổ D, kiểm tra 79 bảng và quyền truy cập. TP-024 đóng sau khi người dùng xác nhận Alpha/Beta chỉ là hai tenant giả, không có đầu mối hay backup thật.
- TP-025/026 sửa hủy đơn đang mở và bảo toàn tồn/đơn còn lại khi hủy trong wave. Portal xem đơn theo quyền chủ hàng; thao tác ghi đơn qua Portal bị từ chối. Test Lead xác nhận M07 và M09 đạt, 102/102 test mục tiêu và hai build đạt.
- Trước lượt M06 trên revision tích hợp, TP-010 ghi nhận **19/22 đạt, 3 SKIP** qua nhiều lượt và revision. M18 xác nhận phạm vi token; M19 xác nhận Celery chạy tách môi trường; M21 khôi phục PostgreSQL giả với 0 giao dịch fixture mất và 10,156 giây tới smoke test, đạt ngưỡng demo 60 giây.

### Vấn đề còn mở

| Mục | Kết quả mới nhất | Việc cần làm |
| --- | --- | --- |
| TP-010 / M20 · Webhook | **Đã chốt PASS E2E** trên Alpha/Beta tổng hợp, build `37f385c`. HTTPS chính sách mặc định, 503 → 204 ở Alpha, 204 ở Beta, Redis/pubsub riêng. [Báo cáo M20](outputs/tmp/m20-public-sinks-b7e338a0/report.md) | Nếu bật webhook khi mở pilot, xác nhận đích, Redis và phạm vi egress trên môi trường triển khai. |
| TP-010 / M22 · RMA và nhận điều chuyển | **PASS 4/4** trên Alpha/Beta tổng hợp, build `331b589`. Quản lý kho giải phóng hàng cách ly và kho đích xác nhận nhận đủ. | Nếu mở điều chuyển liên kho, xác minh hạn mức tối thiểu hai kho. |
| TP-022 · Baseline/profile WMS | Profile `wms-pilot-fresh-pg18` đã đạt trên DB PostgreSQL 18 trống trong lab. Ledger chỉ ghi snapshot. | Xác nhận profile trước lượt triển khai pilot. Xác minh đường nâng cấp DB khách hàng trên bản sao đại diện và kiểm chứng riêng PostgreSQL 16 nếu dùng cấu hình tương ứng. |
| TP-011/012/014–020 · SaaS và vận tải | Còn danh mục gói/quyền dùng chung, vòng đời thuê bao, nhập dữ liệu và bàn giao, chuyến, đối soát/chốt cước thật, thanh toán và tự phục vụ. TP-015 bị chặn vì chưa xác nhận nguồn dữ liệu chuyến/cước. | Chốt chính sách hết hạn, dữ liệu đầu vào và người duyệt phạm vi trước các bước phụ thuộc. Demo React hiện dùng dữ liệu mẫu. |

Trước khi duyệt pilot, PM cần tổng hợp lại TP-022 và TP-010 theo revision đã tích hợp. Các giới hạn khác từ QA gồm cạnh tranh cập nhật hoặc wave đã soạn một phần, hai test Inbound bị gói Kho trả 403 và mục tiêu RPO/RTO cho dữ liệu khách hàng. Các kết quả synthetic chỉ áp dụng cho phạm vi đã thử.

### Quyết định kỹ thuật

- Giữ Python/Flask và PostgreSQL cho backend, React cho Admin/Portal, React Native/Expo cho Mobile. Giai đoạn đầu dùng một runtime Flask và một DB PostgreSQL riêng cho mỗi doanh nghiệp, tách role, khóa và định tuyến. Chủ hàng trong WMS là đối tượng nghiệp vụ bên trong tenant.
- Gói pilot `warehouse` giới hạn một số tích hợp và số kho. Luồng chạy nền và outbound giữ tắt trong cấu hình pilot đã dùng, chỉ bật theo ca thử cách ly. Thuê bao pilot lưu trong SQLite riêng với revision và lịch sử.
- DB mới dựng theo snapshot đã kiểm chứng. Khi nâng DB cũ, đối chiếu baseline trước, chạy migration theo thứ tự và kiểm checksum từ Git blob để ổn định giữa LF/CRLF. Runner từ chối baseline thiếu bằng chứng. Không áp lại toàn bộ migration lên DB đã dựng từ snapshot.
- Tách phiên cổng khỏi chuyến vận tải. Tách phí thuê bao SaaS, cước thu chủ hàng và cước trả nhà vận tải trong mô hình dữ liệu và báo cáo.
- Toàn bộ fixture, PGDATA, log và báo cáo thử mới đặt trên ổ D. Khi chạy lại dùng DB, port và profile thử riêng, giữ nguyên kiểm tra đích webhook và xác minh TLS. Chốt PASS/FAIL/SKIP theo bằng chứng và ghi rõ revision từng lượt.
- Sale là đầu mối báo cáo và cập nhật Excel; PM điều phối BA, Tech Lead, Ops/DBA, Test Lead và các member trong Orca. Khi retry giữ model đã dùng của từng vai trò, ví dụ Tech Lead Codex GPT-6.3 Astra high và Test Lead Codex GPT-6.2 Sol high cho các lượt đã xác nhận.

### Tiếp tục ở phiên mới

1. Đọc `PROJECT_STATE.md` trước nếu file xuất hiện. Kiểm tra `git status --short --branch` và `git worktree list` để chọn đúng checkout và SHA. Giữ Excel, fixture và báo cáo tách khỏi commit source.
2. Mở Orca local, Run `run_250936c2e927`, PM session `d3a3e085-45d2-4855-83f8-d19d9cd4e6e6`. Lấy trạng thái mới bằng `orca orchestration inbox --environment local --run run_250936c2e927 --limit 20 --full --json`. PM đã bàn giao lượt gần nhất trong `msg_5eb9f85d5e89` (sequence 85). Dispatch M06 `ctx_c73ddf58b6e9`, M20 Tech Lead `ctx_e094560a239d`, M20 Test Lead `ctx_e298598d92bb`, M22 `ctx_a2a473fce604`. Kiểm tra kết quả mới trước khi tạo task trùng.
3. [Excel backlog local](<outputs/01a26920-9d7e-7462-9f90-486838af300e/TP Flow - Backlog SaaS - Dashboard TP-024.xlsx>) đã cập nhật ở `Backlog!J17` và `Tổng quan!D14`. Có **24 ticket, 13 hoàn tất, 11 còn mở**. TP-010 đang **Đang làm**, với 20/22 ca đạt và 2 SKIP.
4. Xác nhận hostname và Chrome/TLS, gói/quota runtime, đường migration và phục hồi, bộ tệp nhập và người ký trên [phiếu bàn giao pilot](../tp-flow-main/docs/tp-flow-pilot-handover.md#điều-kiện-quyết-định-phát-hành). PM xét quyết định mở pilot khi đủ bằng chứng.

### Cập nhật sau lượt tiếp tục

- Khi đối chiếu Orca trước lượt M06, tin mới nhất của run là `msg_5eb9f85d5e89` (sequence 85), ghi nhận 19/22 ca đạt. Kết quả tại đây đã cập nhật bằng chứng M06.
- Revision tích hợp cục bộ `4450dce`, nhánh `codex/tp-flow-pilot-integration`, checkout `D:/workspace/phuoc/WMS/tp-flow-pilot-integration`. Revision kế thừa `532ee84` và bổ sung TP-021, runbook TP-009, ma trận TP-010. Dùng checkout này khi chạy nghiệm thu tích hợp.
- Trên `4450dce`, **106/106** kiểm thử API mục tiêu đạt trên PostgreSQL 18 cục bộ với dữ liệu giả, **15/15** kiểm thử manifest và runner đạt, build Admin/Portal đạt, `git diff --check` đạt. Cluster PostgreSQL thử đã dừng. Admin dùng `npm ci --legacy-peer-deps` rồi bổ sung `react-is@17.0.2` theo lockfile trong `node_modules` vì `npm ci` chuẩn báo thiếu mục `@emnapi`. [Log API](outputs/tmp/tp-pilot-sql-6c201c80/pytest.log)
- TP-022 đã tái hiện ở `4450dce`: chưa có profile được phê duyệt, snapshot chứa 19 câu lệnh khai báo hàm và 19 câu lệnh tạo trigger. Preflight dừng tại `schema.sql: unsupported CreateFunctionStmt`. Cần chốt phạm vi SQL được phép và bằng chứng baseline trước khi phê duyệt profile. Luồng nâng cấp khách hàng vẫn cần bản sao đại diện và tiêu chí nghiệm thu riêng.
- **M06 PASS trên `4450dce`**. CA lab được nạp vào profile Chrome thử trên ổ D. Chrome xác thực TLS trên bốn hostname, từ chối sai SAN và profile đối chứng vẫn từ chối CA. Staff/Portal đăng nhập và gọi `/me` thành công ở cả hai tenant. Cookie có `Secure`, `SameSite=Strict`, cookie phiên có `HttpOnly` và yêu cầu sang tenant kia trả 401 mà không gửi cookie. Chrome, API và PostgreSQL lab đã dừng. [Bằng chứng](outputs/tmp/tp010-close-msg_a79a9f9edcec/m06/run-glhzta3z/evidence.json)

Bằng chứng: [Tổng hợp ba ca còn lại](outputs/tmp/tp010-close-msg_a79a9f9edcec/sale-summary.md) · [TP-010 tổng hợp trước đó](outputs/tmp/tp010-pm-run_250936c2e927/sale-summary.md) · [M06](outputs/tmp/tp010-close-msg_a79a9f9edcec/m06/report.md) · [M20 QA](outputs/tmp/tp010-close-msg_a79a9f9edcec/m20-qa/report.md) · [M22 phiếu nghiệp vụ](outputs/tmp/tp010-close-msg_a79a9f9edcec/m22/phieu-quyet-dinh-m22.md) · [TP-026 QA](outputs/tmp/tp026-qa-task_c9d1f66d6d41/report.md).

### Tích hợp Admin và tiến độ TP-022

- Nhánh pilot `codex/tp-flow-pilot-integration` đã nhận theme xanh dương nhạt, logo, hiệu ứng nút/menu và nút **Hoàn tất phiên** trong chi tiết xe ở commit `451d742`. Build Admin, lint mục tiêu và 38 kiểm thử theme đạt trên checkout pilot.
- TP-022 tại `14e83c1`: preflight chấp nhận khai báo hàm và trigger trong snapshot đã được phê duyệt. Các migration chạy tiếp vẫn dùng bộ câu lệnh cũ. 16 kiểm thử manifest/runner đạt. Test tạm trên PostgreSQL 18 kiểm tra dry-run, áp snapshot, audit trigger, 91 mục ledger và chạy lại không phát sinh bước mới. Cluster thử đã dừng. Profile tạm chỉ dùng để kiểm chứng luồng bootstrap. Phê duyệt profile WMS và nâng cấp trên bản sao DB đại diện vẫn còn mở.
- TP-022 tại `40aa15c`: profile `wms-pilot-fresh-pg18` ghim revision nguồn `70e43fa` và áp snapshot cho DB PostgreSQL 18 trống có ghi nhận nguồn gốc. 18 kiểm thử manifest/runner đạt. Lượt PostgreSQL thật xác nhận dry-run chỉ đọc, ledger đúng một mục snapshot (ID -1), chạy lại không có bước mới, chặn DB đã có dữ liệu và chặn lệch trigger hoặc mất bằng chứng nguồn gốc. Cluster thử đã dừng. Nâng cấp DB hiện hữu và PostgreSQL 16 vẫn cần kiểm chứng riêng.
- Bước đầu TP-011 tại `40fec15`: cấu hình runtime và API danh mục dành cho SaaS operator dùng chung định nghĩa gói WMS Kho. 5 kiểm thử SaaS đạt. Kiểm thử Flask với DB mô phỏng xác nhận mặc định 1 kho, cấu hình ghi đè và chặn cả 5 nhóm API tích hợp theo gói. Còn gán gói cho thuê bao và liên kết cấp quyền với quy trình đổi gói.
- TP-011 tại `b4aeb69`: SaaS operator có thể gán WMS Kho từ màn Thuê bao, xem gói trong danh sách và đối chiếu lịch sử. Hồ sơ cũ giữ trạng thái chưa gán cho tới khi operator chọn. 6 kiểm thử API SaaS, build và lint Admin đạt. Chrome đã kiểm tra chọn, lưu và tra lịch sử với dữ liệu mẫu. Đồng bộ gói từ hồ sơ thuê bao sang runtime tenant và nghiệm thu luồng đổi gói còn mở.
- TP-011 tại `e1efed2`: trình khởi động pilot có tùy chọn đọc gói đã gán từ SQLite vận hành theo `WMS_PILOT_TENANT` và truyền quyền vào API khi khởi động. Có `--check-plan` để kiểm tra trước. 10 kiểm thử trình khởi động và 6 kiểm thử SaaS đạt. Lượt PostgreSQL 18 cục bộ xác minh đăng nhập 200, tạo kho đầu 201, từ chối kho thứ hai 409 và Inbound/Event Polling bị chặn 403. API và database thử đã dừng. Compose vẫn dùng cấu hình tĩnh. Nghiệm thu đổi giữa các gói còn chờ thêm gói được phê duyệt.
- TP-011 tại `ff4363d`: `start-wms-pilot.py --subscriptions-db ... --compose` đọc gói trên host, áp quyền cho API của project `wms-<tenant>` và chờ healthcheck. Compose 2.40.3 đã xác minh cấu hình hợp nhất và hạn mức 1 kho, với SQLite vận hành nằm ngoài container. 12 kiểm thử trình khởi động, 9 kiểm thử SaaS và lượt hồi quy quyền trên PostgreSQL 18 đạt. Chưa chạy dựng container do máy hiện tại không có Docker daemon.
- TP-011 tại `70e43fa`: thêm `--compose --verify-plan` để kiểm tra API đang chạy và đối chiếu tenant, chế độ quản lý, mã gói và hạn mức với hồ sơ thuê bao. Lệnh chỉ đọc, báo trường lệch hoặc API chưa sẵn sàng. 16 kiểm thử trình khởi động đạt. Kiểm tra container thực vẫn chờ Docker daemon.
- Bản sửa sau review tại `836d06f`: API xác nhận DB qua kết nối SQLAlchemy thật khi khởi động tenant quản lý; profile TP-022 kiểm tra chính xác định nghĩa của index và khóa ngoại quan trọng; `--verify-plan` dùng token Admin của tenant để đọc quyền runtime từ `system-info`. 17 kiểm thử launcher, 10 SaaS và 18 migration/manifest đạt. Hai lượt PostgreSQL 18 xác nhận quyền runtime, ranh giới xác thực và phát hiện index/FK thiếu hoặc sai. Compose thật để sau theo yêu cầu.
- QA trên `4450dce` đã xác nhận RMA bán được, chuyển tồn vào Staging và hủy đơn khi wave đã soạn một phần. Lượt đó M20 chờ đích HTTPS và Redis/pubsub riêng A/B. M06 còn lần kiểm tra trên hostname/TLS mục tiêu trước khi mở pilot. [Báo cáo QA](outputs/tmp/tp010-independent-20261215/qa/report.md)
- Quyết định M22 đã cập nhật trong [phiếu bàn giao pilot](../tp-flow-main/docs/tp-flow-pilot-handover.md#m22--quyết-định-phạm-vi-pilot) và ma trận hai tenant tại worktree `main`.

### Xác nhận M06 và TP-011 ngày 16/12/2026

- **M06 đã chốt PASS 4/4 trên Chrome pilot local tại `37f385c`.** TLS, cookie và JWT chéo tenant đã qua kiểm tra với dữ liệu tổng hợp. CA tạm đã được gỡ, các dịch vụ thử đã dừng. [Biên bản M06](outputs/tmp/m06-pilot-local-9d6e9783/report.md)
- **TP-011.** Alpha/Beta local dùng WMS Kho cấu hình tĩnh, hạn mức một kho, năm nhóm API tích hợp đều trả 403. Lượt thử launcher với sổ thuê bao tạm áp đúng `managed=true` cho cả hai tenant và từ chối kho thứ hai. [Biên bản TP-011](outputs/tmp/tp011-managed-check-1360ef4e/report.md)

- **Hạn mức pilot Alpha/Beta.** Đã tăng cấu hình local lên hai kho và xác nhận trên cả hai runtime. M22 chạy lại PASS 4/4 trên Chrome với dữ liệu tổng hợp. Kho thứ hai được tạo, kho thứ ba bị chặn. [Biên bản](outputs/tmp/m22-quota2-alpha-beta-be8ec99e/report.md)

- **TP-022.** Đã phục hồi và đối soát hai DB Alpha/Beta local PostgreSQL 18.4. Không có chênh lệch schema/migration cần áp cho build `37f385c`. Profile fresh từ chối đúng các bản sao DB hiện hữu. [Bằng chứng](outputs/tmp/tp022-pilot-copies-5abaa969/evidence.json)

- **TP-009.** Alpha/Beta tổng hợp đã qua backup, restore và rollback PostgreSQL. Cần duyệt RPO/RTO trên cấu hình bàn giao. [Biên bản](outputs/tmp/tp009-alpha-beta-c840418c/report.md)

- **TP-014 / TP-018.** Đã nhập thử và đối soát CSV tổng hợp Alpha/Beta. Đã phục hồi SQLite thuê bao riêng và xác nhận gói/quota bằng launcher. Còn dữ liệu được duyệt, người ký, đầu mối hỗ trợ và quyết định mở pilot. [Biên bản](outputs/tmp/pilot-import-sqlite-c072dda9/report.md)
