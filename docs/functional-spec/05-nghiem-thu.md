# 05. Ma trận nghiệm thu chức năng

[Mục lục](README.md) · [Use case kho](02-use-case-kho.md) · [Use case dịch vụ](03-use-case-dich-vu.md)

Đây là kịch bản kiểm thử, chưa phải biên bản đã chạy. Ghi môi trường, phiên bản, tài khoản theo vai trò, thời điểm, mã chứng từ và kết quả thực tế vào mỗi lượt. Thực hiện các ca ghi tồn, xuất, thanh toán hoặc phục hồi trên dữ liệu thử được phép thay đổi.

## Chuẩn bị dữ liệu

- Hai kho A/B. Trong kho A có staging, bin lưu, bin kiểm kê và khu có thể thuê. Chuẩn bị hai lô cùng SKU với HSD khác nhau, một SKU theo dõi pallet và một SKU thiếu tồn có chủ đích.
- Hai chủ hàng thuộc một tenant, mỗi chủ có tài khoản portal, đơn, tồn và hóa đơn mẫu. Tạo người dùng đủ và thiếu quyền, gồm người chỉ được cấp kho A.
- Khi kiểm SaaS, dùng hai tenant tách DB, bật từng gói/quota cần thử và dùng đích giả lập cho ERP/webhook hoặc môi trường thử của bên thanh toán.
- Dùng [UAT kho](../uat-test-cases.md) cho các ca scan chi tiết và [ma trận hai tenant](../tp-flow-two-tenant-test-matrix.md) cho kiểm tra cách ly pilot.

## Vận hành kho

| Ca | Use case | Thao tác | Kết quả và bằng chứng |
| --- | --- | --- | --- |
| KT-01 | UC-01 | Đăng nhập Admin, Mobile, Portal theo loại tài khoản; thử sai mật khẩu và tài khoản buộc đổi lần đầu. | Có phiên đúng loại, lỗi sai thông tin, quay lại chức năng sau đổi mật khẩu; thử dùng tài khoản portal vào API nhân viên bị chặn. |
| KT-02 | UC-02 | Lọc dashboard theo kỳ/kho có dữ liệu và kỳ trống. | Chỉ số khớp chứng từ mẫu; tài khoản chỉ kho A không suy ra số của kho B. |
| KT-03 | UC-03, UC-04 | Tạo kho/khu/bin, SKU và bin ưu tiên; thử import đúng mẫu rồi gửi một dòng tham chiếu sai. | Bản ghi tốt dùng được khi scan; lỗi cụ thể được báo; đối soát kết quả import theo dòng. |
| KT-04 | UC-05, UC-06 | Lập PO, nhận một phần, sau đó nhận phần còn lại; thử mã ngoài PO và thiếu HSD. | Receipt khớp lượng nhận, tiến độ PO đúng, tồn vào staging và lô lỗi không được ghi. |
| KT-05 | UC-06 | Mất mạng khi quét Receive, khôi phục rồi xử lý hàng đợi trên Mobile. | Phân biệt lượt chờ, thành công và lỗi; số trên PO/receipt khớp lượt nhận hợp lệ. |
| KT-06 | UC-07, UC-10, UC-16 | Cất pallet từ staging; thử quét pallet khác trước khi dùng mã đúng. | Ca sai bị chặn; bin nguồn/đích, mã pallet và màn tồn/bản đồ phản ánh cùng vị trí sau cất. |
| KT-07 | UC-08, UC-09 | Rà SO đủ điều kiện và đơn có cờ giữ; tạo đợt/wave, soạn SKU có hai lô. | Đơn giữ tuân theo điều kiện xử lý; tác vụ ưu tiên lô hết hạn sớm trong tập lô đủ điều kiện; số theo đơn và phiếu soạn khớp. |
| KT-08 | UC-09, UC-17 | Soạn thiếu, thử đóng/xuất trước khi xử lý rồi thực hiện giao phần được phép. | Phần thiếu được ghi; thao tác thiếu điều kiện bị chặn; tồn, fulfillment và backorder khớp lượng đã xuất. |
| KT-09 | UC-17, UC-19 | Check-in xe xuất, đóng đơn, nhập carrier/tracking và xuất. | SO đã xuất có fulfillment; theo dõi lượt xe đúng kết quả của luồng đang cấu hình. |
| KT-10 | UC-18 | Tạo RMA từ đơn đã xuất, nhận một phần rồi thử vượt lượng; mở chứng từ hoàn tiền liên quan. | Tồn tăng đúng lượng vật lý được nhận; vượt lượng bị chặn; chứng từ truy được về đơn nguồn. |
| KT-11 | UC-11, UC-13 | Gửi kiểm kê lệch, thử duyệt bằng tài khoản không có quyền, sau đó duyệt hợp lệ. Thử điều chỉnh có lý do. | Tồn đổi đúng ở bước có quyền, có số trước/sau và lý do để truy vết. |
| KT-12 | UC-12 | Xem lô cận/quá hạn, thử xử lý sai quyền rồi thực hiện đúng quyền. | Danh sách HSD đúng; lô về đúng trạng thái hoặc số lượng sau nghiệp vụ hợp lệ. |
| KT-13 | UC-14, UC-15 | Chuyển bin, chuyển kho trực tiếp và chạy TO. Thử sai kho đích, từ chối duyệt hoặc nhận thiếu theo luồng cấu hình. | Tồn hai đầu khớp; không ghi khi thao tác sai; TO, dòng hàng và ngoại lệ phản ánh đúng tiến độ. |
| KT-14 | UC-16 | Mở layout 2D/3D, thử lưu layout lỗi với người có quyền và gọi lưu với người thiếu quyền. | Xem đúng kho, validator báo lỗi hình học/liên kết, trường hợp thiếu quyền bị từ chối. |
| KT-15 | UC-19 | Tạo lượt xe nhập, gắn PO, hoàn tất và thử hoàn tất lượt không thuộc kho được cấp. | Lượt hợp lệ có biển số, hướng và trạng thái; sai phạm vi kho bị chặn. |

## Vận tải, chủ hàng và SaaS

| Ca | Use case | Thao tác | Kết quả và bằng chứng |
| --- | --- | --- | --- |
| KT-16 | UC-20 | Ghép hai SO cùng kho/ngày/vùng, đủ kg/m³ và thời gian giao nhau. Thêm SO khác vùng hoặc vượt tải; đổi dữ liệu sau khi lấy nhóm. | Chỉ đơn đủ điều kiện được ghép; nhóm cũ phải được kiểm lại khi tạo chuyến; chọn đơn thủ công vẫn sử dụng được. |
| KT-17 | UC-20, UC-24 | Đặt điểm, đổi thứ tự, tính đường bộ; thử thiếu tọa độ hoặc cấu hình Google Routes. | Tuyến và nhãn ghim theo thứ tự; kho đứng đầu tuyến giao; lỗi đường bộ giữ được dữ liệu điểm đã chọn. |
| KT-18 | UC-21, UC-22 | Điều phối, ghi giao thất bại và kết quả tiếp theo, kiểm POD rồi chốt chuyến. | Có lịch sử lần giao; chốt chỉ khi đủ điều kiện; số kiện/cước đối chiếu được. |
| KT-19 | UC-23 | Quét QR trong ca, gửi lại, thử mã hết hạn, sai kho và tự chỉnh công. | Giữ đúng giờ gửi lặp; từ chối ca lỗi; chỉnh hợp lệ có lý do và bản ghi xuất CSV tương ứng. |
| KT-20 | UC-24 | Lưu điểm khảo sát, chuyển trạng thái và lấy điểm từ nhiều trang kết quả. | Trạng thái còn sau tải lại; điểm đã chọn xuất hiện đúng trên tuyến trong phiên làm việc. |
| KT-21 | UC-25, UC-26 | Đặt thuê khu 50 m², 20.000 đ/m²/ngày trong hai ngày; thử đặt nguyên kho cùng kỳ rồi chốt lại. | Tiền thuê 2.000.000 đ; lịch trùng bị từ chối; thử lại không tạo dòng phí trùng. |
| KT-22 | UC-26, UC-27 | Lập hợp đồng thuê bao phí lưu pallet, phát sinh phí thuê và handling. Tạo hóa đơn đúng kỳ, đối chiếu PDF rồi phát hành. | Không tính trùng lưu kho ở phạm vi đã bao; đúng hợp đồng, kỳ và số tiền; hóa đơn phát hành truy được từ Portal. |
| KT-23 | UC-28, UC-29, UC-30 | Cấp quyền portal cho khách A; mở SO và hóa đơn của A; thử lấy tồn/PO/SO/hóa đơn của khách B, hóa đơn nháp và thử gửi yêu cầu tạo SO từ portal. | Dữ liệu A hiển thị theo feature đã cấp; dữ liệu ngoài phạm vi bị chặn; API từ chối tạo SO từ portal. |
| KT-24 | UC-31, UC-32 | Gửi cùng yêu cầu ERP/Dockd hai lần theo khóa của endpoint; thử sai scope; kiểm một chứng từ POS và trạng thái connector. | Kết quả gửi lại tuân theo hợp đồng API, không nhân đôi giao dịch được bảo vệ; lỗi scope và chứng từ quan sát được. |
| KT-25 | UC-33 | Đọc sự kiện theo con trỏ, làm đích webhook trả lỗi, khôi phục rồi replay bản tin đủ điều kiện. | Thấy tiến độ, lần lỗi và kết quả replay/DLQ; phía nhận xử lý bản tin trùng an toàn. |
| KT-26 | UC-34 | Hỏi bằng truy vấn nhanh, thử LLM nếu bật, thử người thiếu quyền hoặc provider lỗi. | Kết quả trong phạm vi, phản hồi fallback/lỗi theo cấu hình và không phát sinh giao dịch tồn do truy vấn gợi ý. |
| KT-27 | UC-35 | Đặt yêu cầu cấp mới, gửi lại cùng nội dung, thử cùng mã khác dữ liệu, rồi cấp/vận hành trên host thử. | Một hồ sơ hợp lệ được cấp; xung đột bị chặn; xác minh đúng DB, tenant, gói và Admin đã đổi mật khẩu. |
| KT-28 | UC-36 | Tạo kho trong gói, thử vượt quota và đối chiếu quyền ghi chuyến sau đổi gói. | Hạn mức và quyền ghi đúng gói xác minh được; UI và API phù hợp. |
| KT-29 | UC-37 | Dùng doanh thu đối soát 280 triệu, tỷ lệ 1%, chiết khấu 10%; thử tạo trùng kỳ đã thu/chờ đối soát. | Phí trước chiết khấu 2,8 triệu, phí thu 2,52 triệu; lưu căn cứ; quy tắc trùng kỳ được áp dụng. |
| KT-30 | UC-38 | Ghi mốc sao lưu đã xác minh; mô phỏng tenant mất kết nối; khôi phục gói ở môi trường thử. | Có trạng thái/cảnh báo thích hợp; mốc backup có tham chiếu; dữ liệu và quyền được kiểm sau khôi phục. |
| KT-31 | UC-28, UC-38, UC-39 | Dùng hai tenant hoặc hai kho thử truy cập chéo, thay cấu hình hợp lệ và kiểm audit. | Ranh giới dữ liệu đúng loại; thao tác có audit truy được theo người, thời gian, đối tượng và kết quả. |

## QA cuối trước bàn giao

Chạy các ca dưới đây trên **build và database ứng viên bàn giao**, không dùng database chứa dữ liệu khách thật nếu chưa được duyệt. Mỗi ca phải ghi PASS, FAIL hoặc N/A kèm lý do; N/A cần PM/chủ nghiệp vụ duyệt. Không ký GO nếu còn lỗi P0/P1, lệch tồn/lương, hoặc lỗi phân quyền/cách ly tenant.

| Ca | Phạm vi | Thao tác cuối | Bằng chứng tối thiểu |
| --- | --- | --- | --- |
| KT-32 | UC-23, chốt lương | Tạo ca cho nhân viên khác; ghi/chỉnh công qua quản lý và xem lịch sử. Đặt đơn giá, hệ số, phụ cấp và khấu trừ. Chốt kỳ; tải CSV chính thức; thử sửa công, thêm khoản và đổi rate trong kỳ đã khóa. Thử chốt khi còn ca mở, thiếu rate, tổng âm và kỳ chồng lấn. | Bảng trước/sau chốt, CSV, người/thời điểm chốt, các lỗi từ chối và xác nhận dữ liệu không đổi sau các thao tác bị chặn. |
| KT-33 | UC-20, Google Maps/GPS | Tính tuyến nhiều điểm và đổi thứ tự; thử cấu hình Google Routes lỗi/thiếu quyền. Trên thiết bị HTTPS, cấp quyền vị trí, từ chối quyền, mất GPS và thử vị trí cũ. | Ảnh tuyến/điểm dừng, request ID hoặc log lỗi đã che key, tọa độ/thời điểm thu được, trạng thái UI khi quyền vị trí bị từ chối. |
| KT-34 | UC-28, yêu cầu đơn Portal | Chủ hàng gửi yêu cầu tạo đơn; Admin duyệt và từ chối yêu cầu khác. Gửi trùng, thiếu SKU/quyền và thử tài khoản chủ hàng khác đọc yêu cầu. | Mã yêu cầu, trạng thái trước/sau, đơn chỉ tạo đúng một lần khi duyệt, audit và bằng chứng cách ly chủ hàng. |
| KT-35 | UC-18, UC-45, chênh lệch RMA/chuyển kho | Ghi nhận thiếu, thừa, hỏng; người có thẩm quyền phân loại và người khác duyệt. Thử tự duyệt, sai kho, gửi lại và đóng xử lý. | Phiếu gốc, lượng thực nhận, quyết định/lý do, audit, tồn trước/sau và chứng cứ không ghi tồn hai lần. |
| KT-36 | UC-25–27, giá thuê | Thử bảng giá theo kỳ/đơn vị, tiền cọc, hoàn cọc, bồi thường và ngưỡng giá; đặt trùng, kết thúc/hoàn trả và phát hành hóa đơn. | Hợp đồng, bảng giá hiệu lực, phép tính có thể đối soát, sổ giao dịch/cọc, hóa đơn và audit. Ghi rõ quy tắc nghiệp vụ đã được chủ nghiệp vụ duyệt. |

### Phiếu ghi kết quả và ký bàn giao

| Trường | Giá trị cần ghi |
| --- | --- |
| Build / Git SHA |  |
| Phiên bản schema / migration cuối |  |
| Môi trường, tenant, kho |  |
| Người chạy và thời gian (múi giờ) |  |
| Tài khoản/role đã dùng (không ghi mật khẩu) |  |
| Kết quả từng ca KT-01–KT-36 |  |
| Link bằng chứng, log đã che bí mật, mã chứng từ |  |
| Bug còn mở, mức độ, owner và hạn xử lý |  |
| N/A đã được duyệt bởi |  |
| QA / chủ nghiệp vụ / Ops / PM và quyết định GO-NO-GO |  |

### Phụ thuộc môi trường ngoài

- Google Maps cần key giới hạn đúng domain/app và bật đúng API; GPS trình duyệt cần HTTPS và thiết bị cho phép vị trí. Nếu không có, KT-33 ghi BLOCKED hoặc N/A, không ghi PASS.
- PayOS/nhà cung cấp thanh toán, webhook/ERP và SaaS cần sandbox, tenant test, quyền truy cập và endpoint được duyệt. Dùng mock chỉ xác nhận hợp đồng nội bộ, không thay thế nghiệm thu với nhà cung cấp.
- Mobile cần build cài trên thiết bị được chọn; kiểm camera, mạng, vị trí và cấu hình API của build đó. Web Admin/Portal không thay thế kiểm thử thiết bị thật.
- Backup/restore phải chạy trên bản sao cách ly; lưu checksum, mốc backup, thời gian phục hồi và kết quả đối soát. Không thử restore đè lên database nguồn.

### Lượt smoke QA local · 30/12/2026

**Kết luận: CHƯA ĐỦ ĐIỀU KIỆN KÝ GO.** Lượt này chạy trên Windows local, PostgreSQL local, Admin `localhost:4000`, API `127.0.0.1:5000`. Build hiển thị `v1.30.0`; Git HEAD `08ec25e` nhưng working tree có thay đổi chưa commit, vì vậy SHA này không đại diện đầy đủ cho artifact đang chạy. Chỉ ghi các quan sát đã kiểm tra; không suy rộng thành nghiệm thu chức năng đầu cuối.

| Ca | Kết quả lượt chạy | Bằng chứng / giới hạn |
| --- | --- | --- |
| KT-01 | **PARTIAL PASS** | Đăng nhập Admin và vào được dashboard; không chạy đăng nhập Mobile/Portal, sai mật khẩu hoặc đổi mật khẩu lần đầu. |
| KT-32 | **PASS (chạy lại trên DB QA riêng)** | Ngày 2026-12-30: ca cho nhân viên QA, 420 phút gồm 60 phút tăng ca; 240.000 đ tiền thường + 60.000 đ tăng ca + 50.000 đ phụ cấp - 10.000 đ khấu trừ = 340.000 đ. Snapshot chốt và CSV đã xác minh; sửa công, thêm khoản và đổi đơn giá đều bị từ chối HTTP 409. Chi tiết rerun bên dưới. |
| KT-33 | **BLOCKED** | Trang Chuyến giao mở được nhưng trả danh sách rỗng; không có chuyến/điểm để tính tuyến. Không có lượt nghiệm thu GPS trên thiết bị thật. |
| KT-34 | **BLOCKED** | Chưa có yêu cầu đơn Portal mẫu để duyệt/từ chối và Portal dev server không chạy trong lượt này. |
| KT-35 | **NOT RUN** | Chưa tạo fixture RMA/chênh lệch riêng cho lượt QA này; chưa đối soát tồn và quyền duyệt. |
| KT-36 | **BLOCKED** | Trang thuê mở được nhưng hiện không có phiếu thuê; chưa có fixture hợp đồng/tài sản/bảng giá để xác nhận phép tính và giao dịch cọc. |
| API health | **PASS** | `GET /api/health` trả HTTP 200. |

**Rerun KT-32 · 30/12/2026:** chạy qua API/Admin cô lập trên DB `sentry_payroll_closeqa_20261230_prodlike` (API `127.0.0.1:5001`, Admin `127.0.0.1:4001`), kho 1. Kỳ 30/12/2026 chốt thành closure `1` lúc `16:27:32 +07:00`, một nhân viên, tổng `340.000 đ`. Đọc lại kỳ trả đúng snapshot đã chốt; CSV chính thức có nhân viên và 420 phút. Ba thao tác hậu chốt (chỉnh công, thêm phụ cấp, sửa rate) cùng trả `409 attendance_payroll_period_closed`; snapshot không đổi. Lần chạy đầu phát hiện lỗi `AttributeError` do helper khóa kỳ gọi `toordinal()` trên sentinel số nguyên; đã sửa tại `api/routes/admin/admin_attendance.py` và rerun thành công. DB demo hiện tại không bị chốt hay thay đổi.
**Lỗi console:** lượt mở trang ghi nhận log kết nối Vite và thông báo React DevTools; không thấy exception JavaScript trong phần console đã đọc. Đây không thay thế kiểm tra Network, API theo từng nghiệp vụ hoặc kiểm tra thiết bị.

**Để hoàn tất ký QA:** nạp fixture Portal request, RMA, hợp đồng thuê và chuyến nhiều điểm; chạy lại KT-33–KT-36 trên cùng Git SHA/build sẽ bàn giao; gắn ảnh/log đã che bí mật; chạy backup/restore và các ca đa tenant trên environment đích; Test Lead, chủ nghiệp vụ, Ops và PM ký kết quả.

## Trình tự demo

1. Đăng nhập Admin. Mở Dashboard, xem hai kho, tồn, bản đồ và quyền người dùng.
2. Lập PO và chạy nhận → staging → cất. So receipt với tồn theo lô/bin.
3. Lập SO, in phiếu nếu cần, chạy soạn → đóng → xuất. Đối chiếu lượng trên fulfillment.
4. Thử một nhánh lỗi như sai pallet, xuất thiếu hoặc kiểm kê lệch, rồi thử xử lý đúng quyền.
5. Bật môi trường phù hợp để demo chuyến giao, hóa đơn 3PL và Portal. Chạy chấm công, tích hợp và SaaS bằng tenant hoặc công cụ đã cấu hình cho từng ca.
