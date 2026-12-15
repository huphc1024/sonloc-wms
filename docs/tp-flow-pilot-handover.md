# Bàn giao và nghiệm thu pilot WMS Kho

TP-014 / TP-018 · Bản dự thảo để đội vận hành và chủ nghiệp vụ điền. Nhánh tham chiếu khi soạn là `main` tại `836d06f`. Phiếu nghiệm thu phải ghi SHA thực tế đã triển khai.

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

## Điều kiện quyết định phát hành

| Mục | Bằng chứng cần có trước khi ký |
| --- | --- |
| TP-010 / M06 | Kiểm tra Chrome/TLS, đăng nhập, cookie và cách ly phiên trên hostname triển khai. |
| TP-010 / M20 | Webhook đầu cuối với đích HTTPS được hệ thống chấp nhận và Redis/pubsub riêng cho hai tenant. Đối chiếu chữ ký, retry và hiệu ứng theo `event_id`. |
| TP-010 / M22 | Đã triển khai giải phóng hàng cách ly và xác nhận nhận đủ tại kho đích. Còn nghiệm thu M22 trên build pilot. |
| TP-011 | Xác nhận gói WMS Kho và hạn mức đang áp trên môi trường đích. Nếu triển khai bằng Compose, dựng container thật và chạy `--verify-plan`. |
| TP-022 | Xác nhận baseline cho DB mới hoặc kết quả nâng cấp trên bản sao đại diện của DB hiện hữu. Bổ sung kết quả PostgreSQL 16 nếu dùng phiên bản đó. |
| TP-014 / TP-018 | Ký đối soát dữ liệu, QA, vận hành và quyết định GO/NO-GO. Xác nhận backup/restore và RPO/RTO theo [runbook TP-009](tp-flow-pilot-backup-restore.md). |

Nếu một ca được đề xuất **Không áp dụng**, ghi lý do, phạm vi và người duyệt theo ma trận. Giữ quyết định **Chờ duyệt** khi còn thiếu bằng chứng bắt buộc hoặc chữ ký. Khi phát hiện ghi chéo tenant, sai quyền hoặc lệch số liệu, dừng bàn giao và mở phiếu xử lý trước khi chạy lại.


## M22 · Quyết định phạm vi pilot

- **Hàng cách ly.** Quản lý kho được quyền giải phóng hàng cách ly tại kho mình quản lý. QA phải xác nhận người có quyền giải phóng được, tài khoản thiếu quyền hoặc quản lý kho khác bị từ chối, và hàng còn cách ly chưa được tính vào tồn có thể cấp phát. Đối chiếu tồn trước/sau cùng nhật ký người thao tác, thời điểm, SKU, số lượng, lý do và vị trí đích.
- **Nhận điều chuyển.** Kho đích phải xác nhận đã nhận hàng bằng thao tác riêng. Duyệt ở kho nguồn và chuyển vào Staging là các bước trước xác nhận nhận hàng. Lệnh chỉ hoàn tất khi có xác nhận của người được cấp quyền tại kho đích. QA phải đối chiếu biên nhận, tồn nguồn/đích, ca tài khoản chỉ có quyền ở kho nguồn và lần gửi lại xác nhận để bảo đảm tồn chỉ được ghi nhận một lần.
- **Cần đặc tả thêm.** Người chịu trách nhiệm phân loại hàng hoàn và quy tắc nhận từng phần, xử lý thiếu/thừa/hỏng vẫn cần chốt trước khi triển khai các tình huống đó.
- **Trạng thái.** Đã triển khai giải phóng hàng cách ly và xác nhận nhận đủ tại kho đích. Khi cấu hình pilot, tạo ô loại Cách ly, gán trang Tồn kho và quyền Giải phóng hàng cách ly cho quản lý có kho được phân công. Quản lý thao tác từ màn Tồn kho, chọn ô lấy hàng đích cùng kho và ghi lý do. Luồng này áp dụng cho tồn ngoài pallet. Còn nghiệm thu hai tenant trên build pilot.
