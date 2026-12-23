# Gợi ý ghép xe hàng

## Luồng điều phối

1. Vào **Chuyến giao hàng → Tạo chuyến**, chọn kho xuất và mở **Gợi ý ghép xe**. Bấm **Khai báo** ở đơn đã xuất đủ điều kiện lập chuyến. Lưu khu vực giao, ngày giao, khung giờ, số kiện đã đóng, tổng khối lượng kg và thể tích m³.
2. Chọn ngày giao và nhập tải trọng, thể tích còn có thể xếp của xe. Bấm **Tìm đơn ghép**.
3. Kiểm tra nhóm đơn, tổng kg/m³ và khung giờ chung. Bấm **Dùng nhóm gợi ý** để đưa các đơn và số kiện vào biểu mẫu lập chuyến. Nếu biểu mẫu đã có đơn, thao tác này yêu cầu chọn **Thay các đơn đã chọn bằng nhóm này**. Điều phối xác nhận và tạo chuyến theo luồng hiện có.

## Quy tắc

- Gợi ý chỉ xét các đơn đủ điều kiện ở cùng kho xuất, cùng ngày và cùng khu vực giao. So tên khu vực sau khi chuẩn hóa chữ hoa/thường và khoảng trắng. Các đơn trong nhóm phải có khoảng thời gian giao chung với thời lượng dương.
- Mỗi nhóm có từ hai đơn trở lên. Tổng khối lượng và thể tích không vượt hai giới hạn đã nhập. Đơn thiếu dữ liệu, đã vào chuyến khác hoặc không đủ điều kiện bị loại khỏi gợi ý.
- Bản đầu xét tối đa 250 đơn đủ điều kiện theo thứ tự khu vực, khung giờ và mã nội bộ. Hệ thống trả một nhóm khả thi, ưu tiên số đơn ghép trong các nhóm tìm được. Điều phối dùng địa chỉ và tình trạng đường thực tế để chọn xe và thứ tự giao.
- Khi tạo chuyến từ gợi ý, máy chủ kiểm lại quyền kho, điều kiện đơn, phiên bản thông tin ghép xe, số kiện, khung giờ và tải xe. Nếu có thay đổi, cần lấy lại gợi ý. Bản gợi ý không giữ chỗ cho đơn và không tự xuất giao.
- Có thể lập chuyến bằng luồng chọn đơn thủ công. Nguồn phát sinh gợi ý là thông tin điều phối đã xác nhận trên đơn. Khu vực khảo sát FulfillTrack có thể tham chiếu khi chuẩn hóa tên vùng giao.

## Kiểm chứng

| Tình huống | Kết quả |
| --- | --- |
| Hai đơn cùng vùng và ngày, khung 09:00–12:00 và 10:00–14:00, tổng 800 kg và 5 m³; xe còn 900 kg và 6 m³ | Gợi ý hai đơn với khung chung 10:00–12:00. |
| Đơn khác vùng, khung không giao nhau, thiếu thể tích hoặc đã lập chuyến | Bỏ khỏi nhóm. |
| Điều phối sửa thông tin đóng kiện sau khi xem gợi ý | Chặn tạo từ gợi ý cũ và yêu cầu lấy lại. |
| Chọn nhiều đơn theo tay và gửi tạo chuyến | Giữ hành vi hiện có. |

Áp migration `108` trước khi triển khai tính năng trên API chuyến giao hàng.
