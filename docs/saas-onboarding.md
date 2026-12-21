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

## Tiêu chí nghiệm thu

- Tài khoản operator mới đặt được yêu cầu. Retry tạo đúng một môi trường và một thuê bao.
- Tenant thử có DB và tài khoản Admin riêng. Mật khẩu tạm nằm ngoài sổ SQLite, API và nhật ký.
- Cấp lại không tạo thêm DB hay tài khoản. Báo sai tenant hoặc sai hạn mức không thể đánh dấu sẵn sàng.
- Sau khi đổi mật khẩu và API chạy với đúng gói, xác minh thành công và console hiện trạng thái sẵn sàng.
