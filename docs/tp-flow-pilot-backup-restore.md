# TP-009 — Sao lưu và khôi phục TP Flow pilot

## 1. Chuẩn bị và phân quyền

- Mở phiếu vận hành cho đúng doanh nghiệp. Ghi nguồn, phiên bản PostgreSQL/client và ứng dụng, phiên bản schema/migration, extension, dung lượng, điểm phục hồi yêu cầu và thời gian được phép dừng ghi. Kiểm kê PostgreSQL, SQLite thuê bao (`WMS_SAAS_DATABASE`, nếu cấu hình) và kho tệp/POD nếu có. Xác định dữ liệu dùng chung và phạm vi khôi phục được phép trước khi lấy bản sao.
- Dùng mục tiêu RPO, RTO và lịch tại mục 4 cho đợt bàn giao đầu. Chuẩn bị đủ chỗ cho bản sao và đích, công cụ tương thích với nguồn/đích, danh sách ACL và phiên bản ứng dụng tương thích với schema được khôi phục.
- Tách tài khoản backup chỉ đọc (đủ quyền đọc bảng, sequence và mọi dòng thuộc phạm vi, kể cả bảng có RLS) khỏi tài khoản restore chỉ dùng trên đích. Restore chuyển sang role owner `NOLOGIN`. Role ứng dụng chỉ có quyền chạy nghiệp vụ theo doanh nghiệp. Thu hồi `CONNECT` và `TEMPORARY` của `PUBLIC` trên DB pilot, giới hạn mạng và cấp quyền DB/schema/bảng/sequence rõ ràng theo vai trò. Nếu backup thiếu quyền hoặc dump lỗi, coi bản sao thất bại.
- Dùng cấu hình kết nối đã duyệt và cơ chế cấp thông tin xác thực của môi trường. Kho backup mã hóa, tách khỏi máy nguồn, giới hạn người được đọc/giải mã. Cấp quyền ghi riêng cho tác vụ backup và quyền đọc cho người phục hồi. Ghi nhật ký truy cập và áp dụng thời hạn lưu. Lưu thông tin phục hồi quyền/cấu hình qua kênh quản lý bí mật, tách khỏi gói dữ liệu.

## 2. Sao lưu theo cùng một điểm dữ liệu

### Job PostgreSQL cho tenant SaaS trên host Ops

Dùng job này cho tenant có phạm vi sao lưu là PostgreSQL. Khai báo `DATABASE_URL` của tài khoản sao lưu chỉ đọc trong tệp riêng của Ops, với địa chỉ `127.0.0.1`, cổng, tên DB `wms_pilot_<tenant>` và thông tin xác thực. Thư mục đích phải tồn tại và được kiểm soát quyền theo mục 1. Cấp quyền đọc đủ bảng, sequence và dữ liệu cho tài khoản job. Gói chứa dữ liệu khách nên dùng kho lưu trữ bảo vệ và tách khỏi máy nguồn khi vận hành thật.

```powershell
python scripts/backup-wms-tenant.py $tenantCode --registry $registry --config $backupConfig --destination $backupRoot --pg-bin $pgBin
& "./scripts/register-tenant-backup.ps1" -Tenant $tenantCode -Registry $registry -Config $backupConfig -Destination $backupRoot -PgBin $pgBin
```

Job kiểm danh tính nguồn, dùng snapshot PostgreSQL nhất quán, kiểm danh mục dump và đọc lại checksum sau khi công bố gói. Gói nằm tại thư mục `<tenant>/<mã-bản-sao>`, gồm `tenant.dump` và `manifest.json`. Chỉ sau khi kiểm xong, job ghi mốc dữ liệu và mã gói vào sổ operator. Giữ log của trình lập lịch để theo dõi mã thoát. Windows mặc định chạy lúc 02:00 và 14:00 giờ host với tài khoản Ops có quyền đăng nhập theo lô. Tuỳ chọn `-Interactive` dành cho diễn tập khi người dùng đang đăng nhập.

Để khôi phục, đối chiếu SHA-256 với manifest rồi dùng quy trình tại mục 3. Nếu tenant cần thêm sổ SQLite hoặc kho tệp, thực hiện quy trình sao lưu đồng bộ bên dưới. Job này chỉ tạo điểm phục hồi PostgreSQL. Việc lưu giữ và dọn các gói cũ theo chính sách Ops.

1. Chặn ghi của doanh nghiệp ở API, tác vụ nền và tích hợp. Chờ giao dịch đang chạy kết thúc và giữ chặn ghi tới khi chụp đủ các thành phần. Ghi mốc UTC, danh tính nguồn, phiên bản và số liệu đối soát trong cùng khoảng dừng ghi. Nếu có kho dùng chung, chỉ lấy dữ liệu trong phạm vi được duyệt và ghi rõ cách khôi phục phạm vi đó.
2. Kiểm tra `current_database()`, `current_user`, `inet_server_addr()` và `inet_server_port()` của service nguồn so với phiếu trước khi dump. Chạy ví dụ dưới đây với tên service đã kiểm tra và thư mục staging riêng có ACL hạn chế.

   ```sh
   pg_dump --dbname='service=tp009_source_backup' --format=custom --file=pilot.dump
   pg_restore --list pilot.dump
   ```

3. Nếu có SQLite, tạo bản sao nhất quán bằng SQLite Online Backup API hoặc `.backup` vào tệp mới. Chạy `PRAGMA integrity_check;` (kết quả `ok`) và `PRAGMA foreign_key_check;` (không có dòng lỗi). Nếu có tệp đính kèm/POD, sao lưu nội dung và manifest gồm ID tham chiếu, đường dẫn hoặc khóa đối tượng, kích thước và SHA-256. Giữ cùng mốc PostgreSQL, SQLite và kho tệp trong suốt quá trình chụp.
4. Tính SHA-256 cho từng hiện vật và lưu manifest đã bảo vệ cùng mốc dữ liệu, số liệu nguồn và dấu thời gian hoàn tất. Chỉ đánh dấu thành công khi gói đầy đủ, đọc được từ kho backup và khớp SHA-256. Khi đã chụp xong, mở lại ghi nếu nguồn đang vận hành bình thường.

## 3. Khôi phục vào đích mới và đối soát

1. Chuẩn bị một database mới, rỗng từ `template0` trên instance/mạng cách ly, cùng thư mục SQLite và kho tệp trống dành riêng. Ghi host, port, tên DB, owner và đường dẫn/định danh kho đích trong phiếu. Kiểm tra danh tính đích bằng truy vấn như lúc backup, đối chiếu với phiếu, xác nhận khác nguồn và kiểm tra catalog để xác nhận chưa có schema ứng dụng. Giữ ingress, worker, webhook và tích hợp tắt. Kiểm tra tương thích phiên bản, extension và dung lượng trước khi restore.
2. Xác minh manifest, SHA-256 và danh mục dump. Restore vào DB vừa xác nhận, với role owner đã tạo trên đích. Dừng khi lệnh báo lỗi. Tạo đích mới nếu cần thử lại.

   ```sh
   pg_restore --dbname='service=tp009_target_restore' --role=tp009_target_owner \
     --single-transaction --exit-on-error --no-owner --no-privileges --no-tablespaces pilot.dump
   ```

3. Áp lại ACL theo danh sách đã duyệt cho đích. Kiểm tra owner, quyền đọc/ghi của role ứng dụng và quyền truy cập bị từ chối với role ngoài phạm vi. Với SQLite, khôi phục tệp vào đường dẫn mới, áp ACL riêng, chạy lại hai PRAGMA và đối soát thuê bao, revision, lịch sử. Với tệp đính kèm/POD, khôi phục vào kho riêng, kiểm tra kích thước/SHA-256 và đối chiếu tham chiếu giữa DB và kho.
4. So với số liệu nguồn tại mốc sao lưu. Kiểm tra phiên bản schema/migration, constraint/index và sequence cấp ID. Đối chiếu số dòng theo kho/trạng thái, tổng tồn và biến động, chứng từ nhập/xuất/chuyển, đối soát và audit theo phạm vi sử dụng. Kiểm tra bản ghi mồ côi và lấy mẫu chứng từ với ID tổng hợp hoặc đã che dữ liệu. Chạy smoke test nội bộ bằng role ứng dụng, gồm đọc, ghi có rollback và thử cách ly quyền. Ghi kết quả và sai lệch vào phiếu trước khi duyệt mở ghi.

## 4. RPO, RTO và rollback

| Hạng mục | Mục tiêu và lịch vận hành |
| --- | --- |
| RPO | Tối đa **24 giờ**, tính bằng tuổi của điểm phục hồi đầy đủ đã xác minh tại thời điểm sự cố. |
| RTO | Tối đa **4 giờ**, tính từ lúc dịch vụ gián đoạn đến lúc xác minh luồng nghiệp vụ thiết yếu và mở lại truy cập nghiệp vụ. |
| Sao lưu | **02:00 và 14:00 giờ Việt Nam (UTC+7)** mỗi ngày. Trên Windows dùng giờ địa phương tương ứng. Đối chiếu mã thoát và mốc đã xác minh sau mỗi lượt. |
| Giám sát | Mỗi **15 phút**. Nếu quá **45 phút** chưa có kết quả mới, Ops kiểm tra lịch và tiến trình. |
| Cảnh báo sao lưu | Từ **18 giờ**, Ops kiểm tra lỗi và chạy bù. Từ **24 giờ** hoặc chưa có mốc xác minh, Ops mở phiếu sự cố, xác định điểm phục hồi gần nhất và theo dõi đến khi xác minh bản sao mới. |

Mốc sao lưu của console chỉ đại diện cho PostgreSQL khi chạy job PostgreSQL. Nếu cấu hình bàn giao cần cả SQLite thuê bao hoặc tệp/POD, tính RPO từ mốc chung của toàn bộ gói đã đối soát theo mục 2. Khi nghiệm thu host đích, xác nhận hai lịch chạy dưới danh tính Ops khi đăng xuất và đo thời gian phục hồi với bản sao đại diện, gồm đối soát và mở lại truy cập. Số đo lab không thay thế lượt kiểm này.

- Tính RPO thực tế từ mốc dữ liệu chung mới nhất đã xác minh đến thời điểm sự cố hoặc khóa ghi chuyển đổi theo phiếu. Tính RTO từ lúc dịch vụ gián đoạn đến lúc luồng nghiệp vụ thiết yếu sẵn sàng, gồm lấy gói, dựng đích, restore, đối soát và đổi tuyến. Ghi cả thời gian dự kiến còn lại khi cân nhắc tiếp tục.
- Giữ nguồn/endpoint cũ và bản sao đến khi nghiệm thu. Dừng chuyển đổi khi đích sai, checksum hoặc restore lỗi, thiếu dữ liệu/tệp, đối soát hay ACL thất bại, hoặc vượt RPO/RTO đã duyệt. Nếu chưa có ghi mới trên đích và nguồn cũ đã được xác nhận an toàn, phục hồi tuyến/cấu hình cũ rồi kiểm tra trước khi mở ghi. Nếu nguồn cũ lỗi, giữ dịch vụ dừng ghi đến khi chủ hệ thống duyệt điểm phục hồi khác.
- Nếu đích đã có ghi mới, khóa ghi trước, giữ cả hai trạng thái và đối soát giao dịch phát sinh. Chủ hệ thống duyệt phương án bảo toàn hoặc phát lại các giao dịch trước khi đổi tuyến. Ghi quyết định, mốc dữ liệu thực tế và bằng chứng vào phiếu.

## 5. Bằng chứng diễn tập TP-009

- **Đã quan sát (13-12-2026):** PostgreSQL 18.4 cài sẵn trên Windows. `initdb` và `pg_ctl` tạo cluster tạm ngoài các worktree với ACL riêng, SCRAM và listener loopback đã đối chiếu PID. Hai DB tổng hợp có tên riêng trong cluster mới. `pg_dump -Fc`, `pg_restore --list` và SHA-256 đạt (gói 5.856 byte, 2,39 giây gồm kiểm tra gói). `pg_restore` vào DB rỗng và các kiểm tra sau restore đạt trong 3,19 giây. Khớp 2 SKU, 3 biến động, tổng 11 (7 và 4 theo SKU), 0 bản ghi mồ côi, PK/FK/CHECK hợp lệ và ID kế tiếp là 4. Quyền backup, owner đích, quyền ứng dụng và quyền kết nối chéo được kiểm tra. Cluster đã dừng và thư mục tạm đã xóa.
- **Còn phải kiểm tra trước pilot:** RPO/RTO với dung lượng và phiên bản mục tiêu, số liệu nghiệp vụ đầy đủ, backup/restore SQLite và tệp đính kèm/POD nếu dùng, ACL môi trường, smoke test ứng dụng và rollback/đổi tuyến. Ghi RPO/RTO được duyệt và kết quả từng kiểm tra vào phiếu vận hành.

### Diễn tập Alpha/Beta ngày 16/12/2026

Build `37f385c`, PostgreSQL 18.4 và dữ liệu tổng hợp.

| Tenant | Backup và manifest | Từ khóa ghi đến smoke API đích | Rollback đến lần ghi thành công ở nguồn | Giao dịch mất |
| --- | --- | --- | --- | --- |
| Alpha | 1,313 giây | 11,125 giây | 2,062 giây | 0 |
| Beta | 0,922 giây | 8,234 giây | 1,359 giây | 0 |

Mỗi tenant được khóa ghi ở tuyến thử, sao lưu bằng tài khoản chỉ đọc và phục hồi vào PostgreSQL cách ly. Đã đối soát chứng từ, tồn, audit, constraint và sequence. Admin và Portal đọc được đúng dữ liệu tại đích. Tenant đối chứng vẫn ghi được phiếu nhập trong lúc phục hồi. JWT và quyền kết nối chéo bị từ chối.

Đích phục hồi giữ khóa ghi trong thời gian chuyển tuyến. Thao tác ghi thử bằng role ứng dụng chạy trong giao dịch rollback. Sau khi quay về tuyến nguồn, phiếu nhập mới chỉ xuất hiện ở nguồn. Các tiến trình thử đã dừng.

Số đo áp dụng cho dữ liệu tổng hợp và nhánh rollback trước khi đích nhận giao dịch mới. Xác minh mục tiêu tại mục 4 trên cấu hình bàn giao. SQLite và POD/tệp đính kèm cần diễn tập cùng bộ dữ liệu nếu thuộc phạm vi pilot.

### Phục hồi sổ thuê bao SQLite local

SQLite Online Backup API tạo bản sao của sổ thuê bao Alpha/Beta rồi phục hồi vào tệp riêng. `integrity_check` trả `ok`, `foreign_key_check` không báo lỗi. Toàn bộ bảng, gồm thuê bao và lịch sử, khớp nguồn. Launcher đọc đúng WMS Kho và hạn mức hai kho cho mỗi tenant từ bản phục hồi. Tổng thời gian chạy đến khi launcher đối chiếu xong là 2.03 giây. PostgreSQL được diễn tập ở lượt riêng. Sổ SQLite nguồn giữ nguyên.
