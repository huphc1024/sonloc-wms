# Cấp khách mới từ console operator

Operator tạo một yêu cầu trong **Môi trường doanh nghiệp → Cấp khách mới**, gồm mã doanh nghiệp, tên, gói và ngày gia hạn đầu tiên. Hệ thống ghi cùng giao dịch môi trường dự kiến, thuê bao chờ thanh toán và yêu cầu cấp mới. Gửi lại cùng dữ liệu trả kết quả cũ. Mã đã tồn tại với dữ liệu khác trả xung đột.

| Trạng thái cấp mới | Ý nghĩa |
| --- | --- |
| Chờ cấp | Mới có hồ sơ trong sổ operator. |
| Đã cấp DB và Admin | PostgreSQL và tài khoản Admin đã tạo. Cấu hình và mật khẩu tạm nằm trên host riêng. |
| Sẵn sàng | API trả đúng mã tenant, gói và quota sau khi Admin đăng nhập và đổi mật khẩu. |

Ở đợt đầu, operator đặt yêu cầu trên web. Ops chạy CLI trên host được cấp quyền PostgreSQL. Backend web chỉ ghi sổ SQLite. CLI tái dùng script cấp DB và từ chối ghi đè thư mục, role hoặc DB hiện hữu. Gói Kho + Vận tải yêu cầu snapshot có schema chuyến giao. CLI chỉ ghi sẵn sàng sau khi xác minh API local bằng phiên Admin.

## Chạy trên host

Gán `$registry` cho sổ operator, `$provisionRoot` cho thư mục riêng ngoài repo với ACL của Ops, `$maintenanceConfig` cho cấu hình PostgreSQL do Ops quản lý và `$tenantCode` cho mã đã đặt trong console.

```powershell
python scripts/onboard-wms-tenant.py $tenantCode --registry $registry --root $provisionRoot provision --api-port 5520 --maintenance-env $maintenanceConfig
python scripts/start-wms-pilot.py (Join-Path $provisionRoot "$tenantCode/.env") --subscriptions-db $registry
python scripts/onboard-wms-tenant.py $tenantCode --registry $registry --root $provisionRoot verify
```

Ops bàn giao mật khẩu tạm từ tệp `admin-initial.txt` qua kênh an toàn, xóa tệp sau khi bàn giao, rồi người nhận đổi mật khẩu ở lần đăng nhập đầu. Chạy xác minh trong phiên khác khi API đã chạy. CLI hỏi token Admin bằng đầu vào ẩn, hoặc đọc `WMS_PILOT_VERIFY_TOKEN`. Nếu tạo tài nguyên đã hoàn tất nhưng ghi sổ bị gián đoạn, lệnh cấp lại dùng biên nhận trong thư mục riêng. Nếu thiếu biên nhận, Ops kiểm tra phần còn lại trước khi xử lý. Luồng này cấp API local và dữ liệu. Hostname, TLS và frontend phục vụ khách thuộc bước triển khai môi trường.

Sau khi nhận tài khoản, Admin dùng [luồng tự thiết lập kho đầu tiên](saas-warehouse-setup.md) trong Tổng quan dịch vụ.

## Theo dõi sau bàn giao

Operator chọn mã doanh nghiệp trong **Môi trường doanh nghiệp** để xem lần kiểm tra API, phiên bản đang chạy, gói và hạn mức kho thực tế bên cạnh cấu hình hiện hành trong sổ thuê bao. Kết quả là ảnh chụp tại thời điểm kiểm tra. Chạy kiểm tra lại sau khi khởi động, nâng cấp hoặc đổi gói. Nút làm mới trên console đọc kết quả mới nhất từ sổ.

Ops chạy trên host đã cấp tenant. Lệnh kiểm tra dùng cổng loopback đã ghi trong yêu cầu cấp và phiên Admin của tenant, xác minh đúng danh tính tenant trước khi lưu phiên bản hoặc gói. Mất kết nối và lỗi xác minh được hiển thị riêng. Token chỉ dùng trong yêu cầu HTTP và không ghi vào sổ.

```powershell
python scripts/onboard-wms-tenant.py $tenantCode --registry $registry --root $provisionRoot check-runtime
python scripts/onboard-wms-tenant.py $tenantCode --registry $registry --root $provisionRoot record-backup --verified-at $recoveryPoint --reference $backupTicket
```

Chỉ ghi mốc sao lưu sau khi hoàn thành kiểm tra gói theo [quy trình sao lưu](tp-flow-pilot-backup-restore.md). Truyền mốc dữ liệu của bản sao đã xác minh dưới dạng ISO 8601 có múi giờ, cùng mã phiếu hoặc manifest nội bộ. Ghi lại cùng mốc và mã là an toàn khi thử lại. Mốc cũ hơn không ghi đè bản đã ghi.

### Kiểm tra định kỳ và cảnh báo

Khởi động API operator bản mới để cập nhật sổ SQLite. Với tenant cấp mới, script tạo riêng khóa kiểm tra `WMS_TENANT_MONITOR_TOKEN` trong cấu hình riêng của tenant. Với tenant đã có, Ops lưu khóa ngẫu nhiên riêng cho từng tenant theo cùng tên biến trong cấu hình riêng, rồi khởi động lại API. Dùng giá trị URL-safe có ít nhất 32 ký tự, ví dụ tạo bằng `secrets.token_urlsafe(32)` và ghi trực tiếp qua kênh quản lý bí mật của host. Khóa này chỉ đọc được phiên bản API, tình trạng kết nối DB, gói và hạn mức của tenant. Lệnh kiểm tra chỉ gọi cổng loopback đã lưu trong sổ và đối chiếu tên tenant.

```powershell
python scripts/check-wms-tenants.py --registry $registry --root $provisionRoot
& "./scripts/register-tenant-monitor.ps1" -Registry $registry -ProvisionRoot $provisionRoot
```

Task Windows chạy mỗi 15 phút bằng danh tính Ops có quyền đọc thư mục cấu hình riêng, đọc/ghi sổ SQLite và chạy bằng quyền đăng nhập theo lô. Tác vụ kiểm các môi trường đã bàn giao ở trạng thái Sẵn sàng. Console tự tải lại mỗi phút. Cột **Cảnh báo** hiển thị lỗi kết nối hoặc xác minh, lệch gói/hạn mức, thiếu lượt kiểm tra trong 45 phút, mốc sao lưu thiếu, cảnh báo sớm từ 18 giờ và quá hạn từ 24 giờ. Cảnh báo hết khi quan sát mới hoặc mốc sao lưu mới đáp ứng điều kiện. Xem lịch sao lưu và mục tiêu phục hồi trong [runbook sao lưu và khôi phục](tp-flow-pilot-backup-restore.md#4-rpo-rto-và-rollback).

Trên máy thử bị giới hạn quyền, thêm `-Interactive` khi đăng ký lịch giám sát hoặc sao lưu. Windows chỉ có thể kích hoạt lịch này khi tài khoản chạy job đang đăng nhập và chính sách máy cho phép chạy tác vụ. Khi cần kiểm tra ngay trong phiên hiện tại, chạy trực tiếp lệnh Python ở trên. Mốc kiểm tra vẫn được ghi vào console.

## Tiêu chí nghiệm thu

- Tài khoản operator mới đặt được yêu cầu. Retry tạo đúng một môi trường và một thuê bao.
- Tenant thử có DB và tài khoản Admin riêng. Mật khẩu tạm nằm ngoài sổ SQLite, API và nhật ký.
- Cấp lại không tạo thêm DB hay tài khoản. Báo sai tenant hoặc sai hạn mức không thể đánh dấu sẵn sàng.
- Sau khi đổi mật khẩu và API chạy với đúng gói, xác minh thành công và console hiện trạng thái sẵn sàng.
