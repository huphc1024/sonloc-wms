# Nghiệm thu gia hạn SaaS qua payOS

Đã kiểm Admin, API và sổ SQLite bằng payOS mô phỏng. Lượt kết nối thật cần quyền sử dụng kênh thanh toán và phê duyệt giao dịch thử. payOS dùng môi trường thanh toán thật cho lượt thử tích hợp. [Môi trường test payOS](https://payos.vn/docs/moi-truong-test/)

## Chuẩn bị

1. Chọn môi trường SaaS operator riêng với một tenant thử và một tenant đối chứng. Sao lưu sổ `WMS_SAAS_DATABASE`. Ghi lại ngày gia hạn, trạng thái thanh toán, revision và số mục lịch sử của hai tenant.
2. Kiểm tra `WMS_SAAS_OPERATOR_IDS`. Cấp `WMS_PAYOS_CLIENT_ID`, `WMS_PAYOS_API_KEY` và `WMS_PAYOS_CHECKSUM_KEY` cho tiến trình operator qua kho bí mật. Đặt `WMS_PAYOS_RETURN_URL` là URL HTTPS của console. `WMS_PAYOS_CANCEL_URL` mặc định dùng cùng URL.
3. Trên môi trường thử đã duyệt, bật `WMS_PAYOS_ENABLED=1`, khởi động lại operator và đăng ký webhook HTTPS `POST /api/saas/payments/payos/webhook` cho đúng kênh nhận VND. Kiểm tra mục thanh toán trên màn **Thuê bao** bằng tài khoản operator.

## Một giao dịch nghiệm thu

1. Chọn tenant thử, nhập số tiền VND đã duyệt và ngày gia hạn mới. Bấm **Tạo link thanh toán**. Ghi mã đơn, mã link và số tiền. Tải lại màn hình để xác nhận vẫn là cùng một đơn đang chờ. Link checkout phải thuộc `https://pay.payos.vn`.
2. Thực hiện khoản thanh toán đã duyệt một lần. Kiểm tra webhook và tải lại hồ sơ. Nếu hồ sơ còn chờ, bấm **Đối soát lại** trên đơn hiện có. URL quay về chỉ dùng để điều hướng. Backend xác minh thông báo và đối chiếu kết quả tra cứu trước khi cập nhật thuê bao.
3. Đối chiếu hồ sơ thuê bao chuyển sang `paid`, ngày hạn đúng, revision tăng một và lịch sử có đúng một mục gia hạn mới. Đối soát lại cùng đơn phải giữ nguyên các số liệu này. Tenant đối chứng giữ nguyên. Kiểm tra tenant thử đọc ngày hạn mới sau khi đồng bộ qua launcher hiện có.

## Xử lý khi chưa xác nhận

| Trạng thái | Thao tác |
| --- | --- |
| Chờ và chưa có link sau lỗi tạo | Thử lại cùng số tiền và ngày hạn để khôi phục đơn đã lưu. Nếu tiến trình vừa bị dừng giữa lúc tạo, chờ tối đa 60 giây để khóa tạo hết hạn. |
| Chờ dù người trả báo đã chuyển | Đối soát đơn hiện có và khớp mã đơn, mã link, số tiền, tiền tệ trên kênh nhận. Khi thiếu bằng chứng VND hoặc số tiền lệch, giữ hồ sơ chờ để xác minh. |
| `needs_review` | Khoản tiền đã xác nhận nhưng thuê bao đã thay đổi trước khi hệ thống ghi gia hạn. Đối chiếu lịch sử sửa tay và khoản tiền, rồi ghi quyết định xử lý theo quy trình thuê bao. |

Khi kết thúc lượt thử, đối chiếu các link đã phát với giao dịch bên payOS trước khi tháo webhook và đưa `WMS_PAYOS_ENABLED` về `0`. Giữ sổ và lịch sử của lượt thử để truy vết. Bản ghi nghiệm thu gồm SHA ứng dụng, tenant, mã đơn, mã link, số tiền, thời điểm, revision trước/sau và kết quả đối chứng. Che thông tin người trả và dữ liệu xác thực trước khi chia sẻ.
