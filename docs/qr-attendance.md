# Chấm công QR theo ca và kho

- Bật theo tenant bằng `WMS_ATTENDANCE_ENABLED=1` sau migration 105. Dùng tài khoản nhân viên hiện có. Cấp **Chấm công** để quét/xem công cá nhân, **Quản lý chấm công** để lập ca, mở QR, chỉnh và xuất công ở các kho được gán. ADMIN của tenant có quyền quản lý tất cả kho. Console SaaS dùng riêng.
- Mỗi ca có tên, kho, giờ bắt đầu/kết thúc, dung sai đi muộn và về sớm (0–120 phút). Hiển thị theo giờ Việt Nam (UTC+7); ca qua đêm thuộc ngày bắt đầu và dài tối đa 24 giờ. Quản lý có thể hủy ca chưa có bảng công và lập ca mới.
- Mở QR trên thiết bị tại kho. Mã ngẫu nhiên hết hạn sau 45 giây, gắn với đúng ca và đi qua fragment của URL. Điện thoại mở trang ghi công sau khi quét bằng camera. Nếu đổi mật khẩu lần đầu hoặc đăng nhập quá thời hạn của mã, quét lại mã mới. Người dùng xác nhận giờ vào/ra và thấy kết quả. Chấm vào từ 60 phút trước đến trước giờ kết thúc; chấm ra đến 4 giờ sau giờ kết thúc. Dùng thời điểm máy chủ. Mỗi nhân viên có một bản ghi mỗi ca và tối đa một ca đang mở trong tenant. Gửi lại cùng thao tác giữ nguyên giờ đã ghi.
- Quản lý có thể thêm hoặc chỉnh công cùng lý do, giữ lịch sử trước/sau và người thực hiện. Quản lý không tự chỉnh công của mình. Công chưa có giờ ra hiện là đang mở, kể cả qua ngày; xử lý bằng chỉnh công.
- Phút làm là số phút tròn từ giờ vào đến giờ ra; số phút muộn/sớm là số phút làm tròn lên vượt quá dung sai tương ứng. Không trừ giờ nghỉ hoặc tính lương. CSV UTF-8 theo kho và khoảng ngày bắt đầu ca (tối đa 31 ngày).
- QR ngắn hạn giảm việc dùng lại ảnh cũ. Vì QR có thể được chia sẻ khi còn hạn, bản này xác thực tài khoản/quyền kho và không xác minh vị trí hoặc sinh trắc học.

## Nghiệm thu

Kiểm ca qua đêm, hết hạn, sai kho, thiếu quyền, chấm ra trước khi vào, gửi lại, hai ca cạnh tranh của cùng người, tự chỉnh bị chặn, lịch sử chỉnh, CSV và cờ tắt. Trên điện thoại, kiểm luồng quét khi chưa đăng nhập và QR đổi khi mở tại kho.
