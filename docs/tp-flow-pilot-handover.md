# Bàn giao và nghiệm thu pilot WMS Kho

TP-014 / TP-018 · Bản dự thảo để đội vận hành và chủ nghiệp vụ điền. Bản ứng viên đã xác minh trên `fork/main` là `37f385c`. Phiếu nghiệm thu cần ghi SHA thực tế đã triển khai.

## Đầu vào cần chốt

| Hạng mục | Thông tin cần điền | Vai trò xác nhận |
| --- | --- | --- |
| Phạm vi | Mã tenant, kho, chức năng bật, dữ liệu mẫu hay dữ liệu khách | PM và chủ nghiệp vụ kho |
| Triển khai | Hostname Admin/Portal, phiên bản PostgreSQL, cách triển khai, SHA và phiên bản schema | Ops/DBA |
| Tệp nhập | Người cung cấp, mốc dữ liệu, tên tệp và checksum, số dòng và tổng lượng dự kiến theo tenant/kho | Chủ dữ liệu |
| Quyền | Danh sách vai trò và kho được cấp, tài khoản nghiệm thu, người phụ trách hỗ trợ | Chủ nghiệp vụ kho và Ops |
| Nghiệm thu | Người chạy QA, người xác nhận số liệu, người duyệt phát hành, RPO/RTO áp dụng | Test Lead, chủ dữ liệu và PM |

## Nhập thử và bàn giao

1. Chọn bản sao cách ly đúng tenant. Xác nhận mã kho, zone, chủ hàng và ánh xạ SKU. Với DB trống trên PostgreSQL 18, dùng profile baseline đã ghi trong [hướng dẫn migration](../db/migration_runner.md#wms-pilot-fresh-pg18). Với DB hiện hữu, cần hoàn thành thử nâng cấp trên bản sao đại diện trước khi chọn đường triển khai.
2. Tải mẫu CSV từ **Admin → Nhập dữ liệu** của chính build nghiệm thu. Với ô kho, PO và SO, kiểm tra `warehouse_id` khớp môi trường đích. Tạo danh mục kho và zone trước, sau đó nạp ô kho, SKU và chứng từ theo phụ thuộc thực tế. Nếu cần nạp tồn đầu kỳ, dùng nguồn tồn đã duyệt, đối soát trước khi áp điều chỉnh để tránh cộng tồn hai lần.
3. Nhập thử một lô nhỏ trong môi trường cách ly. So số dòng nguồn, dòng chấp nhận, dòng lỗi và lượng theo SKU/kho/ô với kết quả API và tồn. Kiểm tra PO/SO liên kết đúng kho. Nếu nghiệm thu Portal theo chủ hàng, xác nhận đơn có đúng chủ và đối chiếu xem đơn bằng hai tài khoản chủ hàng khác nhau. Khi có dòng lỗi, đối chiếu dữ liệu đã ghi trước khi nhập lại.
4. Ghi kết quả, người chạy, người đối soát và đường dẫn bằng chứng theo [ma trận hai tenant](tp-flow-two-tenant-test-matrix.md#ghi-kết-quả-và-quyết-định). Sau khi đạt, bàn giao tài khoản qua kênh cấp quyền của môi trường, hướng dẫn thao tác, đầu mối hỗ trợ và người trực trong thời gian pilot.

## TP-014 · Nhập thử Alpha/Beta ngày 16/12/2026

Đã chạy bộ CSV tổng hợp qua API Admin nhập dữ liệu, trên DB cách ly riêng cho Alpha và Beta. Các số lượng bên dưới thuộc SKU mới trong kho WH-01. Các tệp CSV và SHA-256 được ghi trong bằng chứng lượt thử.

| Tenant | Dòng nguồn | Nhập | Bỏ qua | Tồn đầu (EA) | PO (EA) | SO (EA) |
| --- | --- | --- | --- | --- | --- | --- |
| Alpha | 6 | 5 | 1 | 5 | 7 | 2 |
| Beta | 6 | 5 | 1 | 8 | 10 | 2 |

Mỗi tenant có một dòng PO dùng SKU không tồn tại. API bỏ qua đúng dòng lỗi, các dòng hợp lệ ghi đúng tenant và kho. Các bước ghi ở tenant đang thử giữ số liệu tenant đối chứng. Sổ thuê bao SQLite khôi phục độc lập giữ đúng gói WMS Kho, quota hai kho và lịch sử. Launcher đọc cấu hình khôi phục thành công cho cả hai tenant.

Để đơn mới từ CSV hiện trên Portal, điền `customer_code` bằng mã khách đang hoạt động. SKU phải thuộc chủ đã chọn. Các dòng bổ sung vào đơn có chủ phải dùng SKU của cùng chủ và cùng kho. Mã khách trên dòng bổ sung phải khớp với chủ đã lưu nếu được điền. Đơn cũ chưa gán chủ giữ nguyên phạm vi truy cập khi nhập thêm dòng. Khi sửa dòng PO/SO lỗi, đối soát các dòng đã ghi và chỉ nhập phần còn thiếu vì import nối dòng vào chứng từ có sẵn. Khi nhập tồn đầu kỳ, đối soát lượng đã ghi trước khi thử lại vì điều chỉnh tồn cộng dồn.


## TP-018 · Bộ dữ liệu mẫu và tài khoản Alpha/Beta local

| Hạng mục | Alpha | Beta |
| --- | --- | --- |
| Kho nguồn và kho đích | WH-01 và WH-02 | WH-01 và WH-02 |
| Chủ hàng chính và chủ đối chứng | OWN-A và OWN-A2 | OWN-B và OWN-B2 |
| SKU, tồn đầu tại WH-01 | TP014-SAMPLE, 5 EA | TP014-SAMPLE, 8 EA |
| Chứng từ thử | PO 7 EA, SO 2 EA | PO 10 EA, SO 2 EA |

Dùng bộ CSV tổng hợp đã đối soát làm bộ đầu vào. Bản bàn giao bỏ dòng SKU lỗi đã dùng cho ca đối chứng. Map ID kho và zone trên từng tenant trước khi nhập. Tạo SO cần Portal qua Admin và gán đúng chủ. Dùng bộ fixture riêng cho M22 để giữ mốc tồn nguồn 13/24 EA trong biên bản.

| Vai trò | Alpha | Beta | Phạm vi cấp |
| --- | --- | --- | --- |
| Admin tenant | alpha-admin | beta-admin | Quản trị tenant và duyệt chuyển kho |
| Quản lý kho nguồn | alpha-manager | beta-manager | WH-01, trang Tồn kho và quyền giải phóng cách ly |
| Nhân viên kho nguồn | alpha-staff | beta-staff | WH-01, quyền nhập, cất hàng, soạn, đóng gói, xuất và kiểm đếm theo nhiệm vụ |
| Nhân viên kho đích | alpha-receiver | beta-receiver | WH-02, quyền Phiếu chuyển kho để xác nhận nhận đủ |
| Chủ hàng chính | alpha-owner | beta-owner | OWN-A hoặc OWN-B, xem tồn, phiếu nhập và đơn xuất của chính chủ |
| Chủ hàng đối chứng | alpha-owner-check | beta-owner-check | OWN-A2 hoặc OWN-B2, cùng quyền đọc trên dữ liệu của chính chủ |

Đã chốt bộ dữ liệu mẫu và nạp vào hai tenant local. Đã tạo sáu tài khoản mỗi tenant theo bảng trên. Kiểm tra đăng nhập, gói hai kho, quyền quản lý cách ly, quyền nhận hàng tại kho đích và cách ly Portal theo chủ đã đạt. Phiên dùng chéo Alpha/Beta trả 401. Cả 12 tài khoản yêu cầu đổi mật khẩu ở lần đăng nhập đầu. Ops bàn giao theo người nhận đã chọn. Hồ sơ phát hành vẫn chờ người ký.

## Triển khai thử pilot local ngày 16/12/2026

| Tenant | Admin | Portal |
| --- | --- | --- |
| Alpha | https://admin.alpha.localhost:5611 | https://portal.alpha.localhost:5711 |
| Beta | https://admin.beta.localhost:5612 | https://portal.beta.localhost:5712 |

Đã dựng bản thử HTTPS trên loopback từ worktree local, gồm thay đổi hạn mức theo thuê bao. Mỗi tenant dùng đúng DB, hồ sơ WMS Kho và hạn mức hai kho. Chrome kiểm tra 4/4 lượt đăng nhập, yêu cầu đổi mật khẩu ở lần đầu và từ chối phiên chéo tenant với 401. Mật khẩu khởi tạo nằm trong thư mục bàn giao riêng.

Bản thử tự dừng khoảng 16:12 16/12/2026 giờ Việt Nam. Khi dừng, tiến trình giám sát gỡ CA tạm và dừng runtime của lượt triển khai thử. Có thể dừng sớm bằng tệp `stop` trong thư mục `D:/wms-pilots/preview-0eb06f5d`. Trạng thái phát hành vẫn chờ người duyệt.

## Điều kiện quyết định phát hành

| Mục | Bằng chứng cần có trước khi ký |
| --- | --- |
| TP-010 / M06 | Đã chốt PASS 4/4 trên bốn hostname pilot local bằng Chrome tại `37f385c`, với dữ liệu tổng hợp. Ops và Test Lead xác nhận lại trên hostname sẽ bàn giao nếu pilot triển khai ngoài máy local. |
| TP-010 / M08–M09 | PASS 4/4 khi chạy lại trên Chrome loopback và PostgreSQL 18.4 tổng hợp cho Alpha/Beta tại `5788bd8`. Đã kiểm danh sách và phân trang theo chủ, thu/cấp lại quyền tồn, SO Admin đúng chủ, Portal trả 404 cho chủ khác và từ chối POST với 403. Sau POST, số đơn, số dòng và lượng giữ chỗ giữ nguyên. Bằng chứng tại `sentry-wms/outputs/tmp/pilot-gate-5788bd8/evidence.json`. |
| TP-010 / M20 | Đã chốt PASS trên Alpha/Beta tổng hợp, build `37f385c`. Nếu bật webhook trong pilot, Ops xác nhận đích HTTPS, Redis/pubsub và phạm vi egress trên môi trường đích rồi chạy smoke test. Nếu pilot tắt webhook, PM ghi Không áp dụng cho môi trường đích. |
| TP-010 / M22 | PASS 4/4 khi chạy lại trên Alpha/Beta tổng hợp, build `37f385c` và hạn mức hai kho. Hai runtime pilot local đã xác nhận cùng hạn mức. |
| TP-011 | Alpha/Beta local đã gán WMS Kho và hạn mức hai kho trong sổ thuê bao vận hành local. Launcher khởi động đúng hai tenant. API xác nhận hạn mức và hành vi tạo kho trên DB thử cách ly. Nếu dùng Compose, chạy container thật và đối chiếu bằng `--verify-plan`. |
| TP-022 | Hai bản sao Alpha/Beta tổng hợp trên PostgreSQL 18.4 đã qua nâng cấp `098`–`102` cho ứng viên `7b3d499`, gồm chạy lại và khôi phục từ backup. Ops xác nhận đường triển khai cho DB đích. DB có baseline khác hoặc PostgreSQL 16 cần diễn tập riêng. |
| TP-009 | Đã diễn tập backup, restore và rollback PostgreSQL trên Alpha/Beta tổng hợp. Mục tiêu bàn giao đầu là RPO 24 giờ và RTO 4 giờ. Nghiệm thu lịch giám sát 15 phút và lịch sao lưu 02:00/14:00 giờ Việt Nam trên host đích. Đã phục hồi SQLite thuê bao local. Xác nhận kho tệp/POD nếu dùng. [Runbook backup/restore](tp-flow-pilot-backup-restore.md) |
| TP-014 / TP-018 | Nhập thử và đối soát bộ CSV tổng hợp Alpha/Beta đã đạt. Chủ nghiệp vụ chốt bộ dữ liệu được dùng, chức năng và danh sách tài khoản. Ops bàn giao quyền và đầu mối hỗ trợ. Test Lead và Ops ký bằng chứng, PM ký GO/NO-GO. |

Nếu một ca được đề xuất **Không áp dụng**, ghi lý do, phạm vi và người duyệt theo ma trận. Giữ quyết định **Chờ duyệt** khi còn thiếu bằng chứng bắt buộc hoặc chữ ký. Khi phát hiện ghi chéo tenant, sai quyền hoặc lệch số liệu, dừng bàn giao và mở phiếu xử lý trước khi chạy lại.


### Phiếu quyết định mở pilot · 18/12/2026

**Trạng thái Chờ duyệt.** Ứng viên local `5788bd8` có cùng mã ứng dụng và schema với `7b3d499`. Build Admin/Portal đạt, M08–M09 đạt trên cả hai tenant tổng hợp và TP-022 đã diễn tập nâng cấp qua migration `102`. Khi ký, ghi SHA thực tế đã triển khai.

| Người xác nhận | Nội dung còn cần điền |
| --- | --- |
| Chủ nghiệp vụ và chủ dữ liệu | Tenant, kho và tính năng trong đợt mở, bộ dữ liệu được duyệt và danh sách tài khoản theo vai trò/kho. |
| Ops/DBA | Hostname Admin/Portal, cách triển khai và đường nâng cấp DB đích, đầu mối hỗ trợ. Nếu hostname/TLS khác lab, chạy lại M06. Nếu bật webhook, xác minh đích HTTPS, Redis và egress theo tenant. Compose đang tạm hoãn. |
| Chủ hệ thống và Ops | Xác nhận đạt RPO 24 giờ và RTO 4 giờ trên phạm vi phục hồi, gồm SQLite hoặc POD nếu dùng. Lượt PostgreSQL tổng hợp trước đó quan sát 0 giao dịch mất, với tối đa 11,125 giây từ khóa ghi đến smoke API. Ghi kết quả kiểm chứng trên cấu hình đích. |
| Test Lead, Ops và PM | Test Lead và Ops ký bộ bằng chứng cho build và môi trường đã chọn. PM ghi GO hoặc NO-GO, phạm vi, thời điểm và người phụ trách. |

## TP-022 · Kiểm tra DB Alpha/Beta hiện hữu ngày 16/12/2026

PostgreSQL 18.4 trên hai tenant local được sao lưu ở chế độ chỉ đọc và phục hồi vào cluster thử. Bản phục hồi của mỗi tenant khớp nội dung 79 bảng, trạng thái 63 sequence và các đối chứng catalog/dữ liệu của baseline. Kết quả kiểm tra lại trên DB nguồn giữ nguyên. Cluster thử và PostgreSQL local được khởi động cho lượt này đã dừng.

Từ bản cấp DB `39a2f4e` tới ứng viên `37f385c`, schema và bộ migration giống nhau. Hai DB giữ phương thức cấp ban đầu. Dry-run profile `wms-pilot-fresh-pg18` từ chối đúng hai bản sao đã có schema và dữ liệu. Lượt kiểm tra này chỉ áp dụng cho Alpha/Beta local và build trên.

### Lượt nâng cấp `098` và `099` trên ứng viên cục bộ

Hai bản sao TP-009 được phục hồi vào cluster PostgreSQL 18.4 cách ly. Lượt thử áp lần lượt `098` và `099` bằng `psql` với `ON_ERROR_STOP=1`. Dữ liệu và sequence sẵn có khớp trước và sau nâng cấp. Các trường chiết khấu mới giữ `NULL` trên bản ghi cũ. Cột, ràng buộc và index chiết khấu khớp khi tạo DB trống từ `db/schema.sql` của ứng viên. Chạy lại hai migration giữ nguyên kết quả. Khôi phục backup vào DB riêng tái lập trạng thái trước nâng cấp cho cả hai tenant.

Profile `wms-pilot-fresh-pg18` vẫn ghim revision baseline cũ. Ops cần xác nhận đường migration cho DB đích trước khi áp ứng viên.

### Lượt nâng cấp `098`–`102` trên ứng viên `7b3d499`

Phục hồi riêng từng backup tổng hợp TP-009 trên PostgreSQL 18.4, chạy lần lượt năm migration bằng `psql` với `ON_ERROR_STOP=1` rồi chạy lại cả chuỗi. Mỗi tenant giữ nguyên dữ liệu cũ trong 79 bảng và trạng thái 63 sequence. Chín bảng mới rỗng ngay sau nâng cấp. Các cột, mặc định, ràng buộc và chỉ mục trong phạm vi migration khớp snapshot cài mới. Hai CHECK cũ của loại đơn bán và trạng thái phiếu chuyển kho giữ nguyên định nghĩa trên từng bản nâng cấp.

Phục hồi lại backup vào hai DB riêng tái lập dữ liệu và sequence trước nâng cấp. Manifest khớp snapshot và 95 migration. Một ca bổ sung trên bản sao Alpha xác nhận phiếu đã duyệt trước migration `100` giữ chế độ `legacy`, phiếu mới mặc định `partial`, và áp lại migration giữ nguyên cả hai. Các cluster thử đã dừng. Bằng chứng cục bộ nằm tại `sentry-wms/outputs/tmp/tp022-098-102/evidence.json` và `legacy-transfer-evidence.json` cùng thư mục.

## TP-011 · Kiểm tra gói WMS Kho trên Alpha/Beta

Cấu hình sẵn có của Alpha/Beta local đặt mã gói `warehouse` và hạn mức một kho. API của cả hai tenant trả 403 `feature_not_in_plan` cho Dockd, POS, Inbound, Event Polling và Snapshot. Alpha trả 401 khi dùng thông tin đăng nhập lưu sẵn. Beta đăng nhập được và trả 403 ở trang thông tin runtime. Kết quả trên hai tenant này gồm đối chiếu cấu hình và quyền tích hợp qua API.

Lượt thử riêng dùng hai DB PostgreSQL 18.4 và sổ thuê bao SQLite tạm. Launcher nhận đúng tenant từ hồ sơ thuê bao. API Admin xác nhận `managed=true`, gói `warehouse` và hạn mức một kho ở cả hai runtime. Mỗi tenant tạo kho đầu với 201, từ chối kho thứ hai với 409, chặn năm nhóm tích hợp với 403 và từ chối JWT tenant kia với 401. Các thao tác tạo kho dùng DB thử. Kiểm tra container Compose chờ môi trường Docker nếu chọn triển khai bằng Compose.

Lượt tiếp theo lưu hạn mức riêng của Alpha/Beta là hai kho trong `D:/wms-operator/subscriptions.sqlite3`. Hai hồ sơ tổng hợp khởi tạo với trạng thái chờ thanh toán và ngày gia hạn tạm. Launcher `--subscriptions-db` đã khởi động cả hai tenant local, health trả 200 và năm nhóm tích hợp vẫn bị chặn đúng gói. Khi dùng cùng sổ thuê bao trên hai DB thử cách ly, `system-info` trả `managed=true` và hạn mức hai kho. Kho thứ nhất và thứ hai trả 201, kho thứ ba trả 409. Các tiến trình chạy kiểm tra đã dừng.

## M06 · Nghiệm thu Chrome trên hostname pilot local

Build `37f385c` chạy hai tenant tổng hợp với PostgreSQL riêng. Chrome kiểm tra `admin.alpha.pilot.test`, `portal.alpha.pilot.test`, `admin.beta.pilot.test` và `portal.beta.pilot.test` qua HTTPS loopback. Cả bốn lượt đăng nhập và `/me` trả 200. Cookie chỉ gửi đến hostname cấp phiên, có `Secure` và `SameSite=Strict`. Cookie phiên có `HttpOnly`. Cookie và JWT được kiểm tra ở cả hai hướng. Phiên sai tenant bị từ chối và phiên đúng vẫn hoạt động.

Chrome từ chối CA chưa tin cậy và chứng thư sai hostname. Lượt chạy dùng CA tạm trong kho tin cậy của tài khoản Windows. Đã đối chiếu theo thumbprint và xác nhận CA thử đã được gỡ khỏi kho chứng thư Windows. Ánh xạ hostname dùng cấu hình của Chrome kiểm thử. Các tiến trình API và PostgreSQL thử đã dừng.

## M20 · Chốt nghiệm thu webhook

**PASS trên bộ dữ liệu tổng hợp Alpha/Beta ngày 15/12/2026.**

Build `37f385c` đạt 58 bài kiểm thử contract. Hai tenant tổng hợp dùng PostgreSQL, Redis và đích HTTPS riêng. Alpha trả 503 rồi 204 với cùng `event_id`. Beta trả 204 một lần. Mỗi đích kiểm chữ ký và ghi một hiệu ứng. Hai Redis chỉ nhận thông báo pub/sub có chữ ký của tenant tương ứng.

Lượt HTTPS đầu tiên dùng tùy chọn nội bộ dành cho phát triển trên loopback, với xác minh TLS bằng CA tạm. API của cả hai tenant từ chối đích loopback khi dùng chính sách mặc định.

Lượt kế tiếp dùng hai hostname HTTPS thử riêng được đăng ký với cả hai cờ nới lỏng ở false. Dispatcher dùng cấu hình production và xác minh TLS mặc định. Alpha đạt 503 → 204 với cùng mã sự kiện, Beta đạt 204 một lần. Chữ ký chéo bị từ chối ở cả hai đích. Các hostname thử có thời hạn và chỉ dùng cho dữ liệu tổng hợp.

## M22 · Quyết định phạm vi pilot

- **Hàng cách ly.** Quản lý kho được quyền giải phóng hàng cách ly tại kho mình quản lý. QA phải xác nhận người có quyền giải phóng được, tài khoản thiếu quyền hoặc quản lý kho khác bị từ chối, và hàng còn cách ly chưa được tính vào tồn có thể cấp phát. Đối chiếu tồn trước/sau cùng nhật ký người thao tác, thời điểm, SKU, số lượng, lý do và vị trí đích.
- **Nhận điều chuyển.** Kho đích phải xác nhận đã nhận hàng bằng thao tác riêng. Duyệt ở kho nguồn và chuyển vào Staging là các bước trước xác nhận nhận hàng. Lệnh chỉ hoàn tất khi có xác nhận của người được cấp quyền tại kho đích. QA phải đối chiếu biên nhận, tồn nguồn/đích, ca tài khoản chỉ có quyền ở kho nguồn và lần gửi lại xác nhận để bảo đảm tồn chỉ được ghi nhận một lần.
- **Cần đặc tả thêm.** Người chịu trách nhiệm phân loại hàng hoàn và quy tắc nhận từng phần, xử lý thiếu/thừa/hỏng vẫn cần chốt trước khi triển khai các tình huống đó.
- **Trạng thái.** Đã triển khai giải phóng hàng cách ly và xác nhận nhận đủ tại kho đích. Khi cấu hình pilot, tạo ô loại Cách ly, gán trang Tồn kho và quyền Giải phóng hàng cách ly cho quản lý có kho được phân công. Quản lý thao tác từ màn Tồn kho, chọn ô lấy hàng đích cùng kho và ghi lý do. Luồng này áp dụng cho tồn ngoài pallet.

### Nghiệm thu M22 ngày 15/12/2026

Build `331b589` đạt trên Alpha và Beta với dữ liệu tổng hợp, hai runtime và hai PostgreSQL 18.4 riêng. Chrome thao tác với API thật qua loopback. Mỗi tenant dùng hạn mức 2 kho trong lượt này để có kho nguồn và kho đích.

| Kiểm tra | Alpha | Beta |
| --- | --- | --- |
| Tồn bán được sau nhận hoàn | 13 → 15 EA | 24 → 27 EA |
| Giải phóng cách ly 1 EA | Cách ly 2 → 1 EA, tồn bán được 15 → 16 EA | Cách ly 3 → 2 EA, tồn bán được 27 → 28 EA |
| Điều chuyển 3 EA trên nhánh fixture riêng | Nguồn 13 → 10 EA, Staging đích 0 → 3 EA | Nguồn 24 → 21 EA, Staging đích 0 → 3 EA |

Mỗi lần giải phóng ghi đúng một nhật ký. Tài khoản thiếu quyền hoặc ngoài phạm vi kho bị từ chối. Lệnh điều chuyển chờ ở `APPROVED` sau duyệt và chuyển `CLOSED` khi tài khoản kho đích xác nhận. Gửi lại giữ nguyên tồn và số nhật ký. API từ chối phiên tenant kia ở cả hai hướng và số liệu tenant đối chứng giữ nguyên qua từng giao dịch.

Với tài khoản chỉ có trang Phiếu chuyển kho, chi tiết phiếu hiển thị ID kho khi trang Kho chưa được cấp quyền. Hai tài khoản kho đích vẫn xác nhận nhận đủ thành công.

**Nghiệm thu độc lập bản sửa sau `95e3555` ngày 17/12/2026.** Test Lead xác nhận PASS trên Chrome, build Admin và 23/23 kiểm thử PostgreSQL 18.4 tổng hợp. Danh sách và chi tiết Phiếu chuyển kho hiển thị `WH-01` và `WH-02` cho tài khoản chỉ có quyền Phiếu chuyển kho dù API danh mục kho trả `403`. Kho nguồn bị từ chối nhận hàng. Kho đích đóng phiếu thành công, và lần xác nhận lặp giữ nguyên tồn Staging cùng đúng một nhật ký `TO_CLOSED`.


### Chạy lại M22 ngày 16/12/2026

Alpha và Beta local đã áp hạn mức hai kho. Build `37f385c` đạt 4/4 ca trên Chrome với dữ liệu tổng hợp trong DB PostgreSQL cách ly. Cả hai tenant tạo kho thứ hai thành công và từ chối kho thứ ba bằng `409 warehouse_limit_reached`. Mỗi tenant chuyển 3 EA và lệnh chỉ đóng sau xác nhận tại kho đích. Giải phóng hàng cách ly và biên nhận gửi lại giữ đúng số tồn và số nhật ký. API và PostgreSQL thử đã dừng.
