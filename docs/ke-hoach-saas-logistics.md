# Kế hoạch triển khai SaaS TP Flow

**Khớp từng chuyến, chốt cước nhanh.**

## Mục tiêu

Đội vận hành TP Flow quản lý máy chủ, phát hành phiên bản, cấp gói, thu tiền và chịu trách nhiệm sao lưu. Mỗi doanh nghiệp mua dịch vụ có môi trường nghiệp vụ và quản trị viên riêng. Khách hàng thao tác qua web, mobile hoặc API theo quyền đã mua.

Mốc đầu tiên là đưa **gói WMS Kho** vào sử dụng cho hai doanh nghiệp thử nghiệm. Sau đó bổ sung vận tải và đối soát trên cùng bản phát hành.

## 1. Gói bán và đơn vị tính

| Gói | Tính năng | Đơn vị tính đề xuất | Điều kiện mở bán |
|---|---|---|---|
| WMS Kho | Nhập, xuất, tồn, kiểm kê, cổng chủ hàng | Phí nền theo số kho hoạt động | Cấp môi trường, sao lưu và khôi phục riêng cho từng doanh nghiệp |
| Kho + Vận tải | Gói Kho, điều xe, chuyến, điểm giao, chứng từ giao và hoàn | Phí nền theo kho, cộng chuyến hoàn tất | Chạy trọn đơn xuất → chuyến → giao hoặc hoàn |
| Logistics Pro | Vận tải, bảng giá, tính phí, đối soát, công nợ, API tích hợp | Phí thuê bao và phí tích hợp theo phạm vi | Chốt một kỳ đối soát thực tế và truy được chứng từ |
| Bổ sung | Kho bổ sung, kết nối ERP, máy chủ riêng | Theo hạng mục | Xác nhận chi phí vận hành và phạm vi hỗ trợ |

Chốt định nghĩa thương mại với khách thử nghiệm trước khi công bố bảng giá. Tính kho theo số kho đang hoạt động. Tính một chuyến khi đã hoàn tất nghiệp vụ, với khóa chống ghi trùng theo doanh nghiệp và mã chuyến. Mỗi kỳ đối chiếu số liệu trước khi lập hóa đơn thuê bao.

## 2. Kiến trúc máy chủ

~~~mermaid
flowchart LR
    OP["TP Flow · Quản trị SaaS"] --> CP["Quản lý doanh nghiệp, gói và thuê bao"]
    CP --> A["Triển khai và cấp quyền"]
    U["Khách hàng · Web, mobile, API"] --> P["Proxy HTTPS"]
    P --> W1["Ứng dụng và worker · Doanh nghiệp A"]
    P --> W2["Ứng dụng và worker · Doanh nghiệp B"]
    A --> W1
    A --> W2
    W1 --> D1["CSDL và kho tệp A"]
    W2 --> D2["CSDL và kho tệp B"]
~~~

**Đề xuất cho giai đoạn đầu:** một bản phát hành, một stack vận hành cho mỗi doanh nghiệp. Các stack có thể đặt trên cùng máy chủ nếu tải cho phép. Mỗi stack dùng tên miền phụ, mạng nội bộ, cơ sở dữ liệu, tài khoản truy cập, hàng đợi và vùng lưu tệp riêng. Điều phối ở tầng proxy theo tên miền đã được cấp. Môi trường thử nghiệm có dữ liệu và thông tin xác thực riêng.

Repo đã có API, portal, admin, worker, Redis và PostgreSQL qua Compose. Cấu hình hiện tại cấp kết nối cơ sở dữ liệu theo tiến trình. Stack riêng theo doanh nghiệp tận dụng cách triển khai này và giảm khối lượng sửa API, worker và tích hợp ở đợt đầu. Các bảng chủ hàng và tài khoản portal tiếp tục phục vụ phân quyền trong từng doanh nghiệp. Rà soát cả stack production lẫn các worker tích hợp khi lập mẫu triển khai.

| Phần vận hành | Trách nhiệm |
|---|---|
| Proxy | HTTPS, định tuyến theo tên miền, nhật ký truy cập |
| Ứng dụng và worker | Phiên bản chung, cấu hình và quyền theo doanh nghiệp, nâng cấp theo đợt |
| Dữ liệu và tệp | Quyền truy cập riêng, bản sao lưu ngoài máy chạy ứng dụng, thử khôi phục từng doanh nghiệp |
| Quản trị SaaS | Danh sách môi trường, phiên bản, thuê bao, hạn mức, lịch sử thao tác, trạng thái cấp dịch vụ |

Tách dữ liệu hoặc worker sang máy chủ riêng khi tải đo được, yêu cầu khôi phục hoặc cam kết dịch vụ của khách cần đến. Chỉ đưa nhiều doanh nghiệp vào chung một tiến trình API sau khi có phương án định danh, cách ly và kiểm thử xuyên suốt. Hạ tầng riêng có thể bán dưới dạng tùy chọn cho khách cần tài nguyên dành riêng.

## 3. Thuê bao và vòng đời khách hàng

1. **Cấp mới:** tạo mã doanh nghiệp và tên miền, cấp stack cùng cơ sở dữ liệu, áp bản migration, cấu hình gói và mời quản trị viên khách hàng. Chạy kiểm tra trước khi bàn giao.
2. **Sử dụng:** API kiểm tra phiên đăng nhập, quyền nghiệp vụ và tính năng đã mua. Kiểm tra hạn mức tại thao tác tạo thêm kho hoặc tài nguyên bị giới hạn. Trang quản trị SaaS lưu ai đã thay đổi gói, thời điểm và kết quả áp dụng.
3. **Gia hạn hoặc đổi gói:** xác nhận thanh toán thủ công ở đợt đầu. Ghi ngày hiệu lực và đồng bộ cấu hình tới stack khách. Hạ gói cần có cách xử lý hồ sơ đang mở và giữ khả năng tra cứu dữ liệu lịch sử theo điều khoản đã chốt.
4. **Quá hạn:** thông báo và áp thời gian gia hạn. Sau thời gian đó chuyển sang chế độ đọc theo thỏa thuận. Chốt quy trình xuất dữ liệu, lưu giữ và kết thúc dịch vụ trước khi onboard khách.

Mô hình quản trị tối thiểu gồm **doanh nghiệp, môi trường, gói, quyền tính năng, thuê bao và lịch sử thay đổi**. Tách **phí thuê bao TP Flow thu từ doanh nghiệp** khỏi **cước kho hoặc cước vận tải doanh nghiệp đối soát với đối tác**. Dùng dịch vụ billing hiện có cho cước nghiệp vụ sau khi kiểm tra bảng giá và sự kiện phát sinh.

### Đổi gói và giảm hạn mức kho

Danh mục có **WMS Kho** (`warehouse`, mặc định 1 kho) và **Kho + Vận tải** (`warehouse_transport`, mặc định 2 kho). Gói Vận tải cấp quyền ghi chuyến khi tenant bật `WMS_DELIVERY_TRIPS_ENABLED=1` và đã áp migration `102`. Hai gói giữ cùng phạm vi API tích hợp. Màn Tổng quan dịch vụ hiển thị số kho đang hoạt động và hạn mức đang áp dụng. API kho chặn tạo hoặc kích hoạt thêm khi chạm hạn mức.

- **Lên lịch.** Trong **Thuê bao**, chọn tenant rồi dùng **Đổi gói hoặc giảm hạn mức**. Ngày hiệu lực lấy từ ngày gia hạn của hồ sơ khi lên lịch, theo giờ Việt Nam. Có thể hủy khi trạng thái là **Đã lên lịch**.
- **Kiểm tra trước khi áp.** Khi đến ngày hiệu lực, Ops dừng API local của tenant và giữ các nguồn ghi khác tạm ngừng trong lúc chuyển cấu hình. Lệnh áp dụng hoãn nếu số kho đang hoạt động vượt hạn mức mới hoặc khi hạ từ Vận tải còn chuyến chưa chốt. Gói hiện hành giữ nguyên nếu kiểm tra không đạt. Sau khi hạ gói, các chuyến cũ vẫn xem, in POD và xuất bảng kê theo quyền sẵn có nếu cờ chuyến giao còn bật.
- **Đồng bộ và xác nhận.** Lệnh áp dụng ghi gói mới vào sổ thuê bao đúng một lần và đặt trạng thái **Chờ xác minh đồng bộ**. Ops khởi động lại tenant rồi xác minh gói và hạn mức từ API đang chạy. Khi đồng bộ lỗi hoặc API còn báo gói cũ, yêu cầu tiếp tục chờ và có thể xác minh lại sau khi khởi động thành công.

Cách chạy trên host dùng launcher hiện hành. Gán `$tenantConfig` và `$registry` bằng đường dẫn cấu hình tenant và sổ thuê bao. Đặt `WMS_PILOT_VERIFY_TOKEN` trong phiên xác minh bằng token Admin của tenant.

```powershell
python scripts/start-wms-pilot.py $tenantConfig --subscriptions-db $registry --apply-plan-change
python scripts/start-wms-pilot.py $tenantConfig --subscriptions-db $registry
python scripts/start-wms-pilot.py $tenantConfig --subscriptions-db $registry --verify-plan-change
```

Chạy lệnh xác minh ở phiên khác sau khi API khởi động. Ca nghiệm thu tối thiểu gồm Alpha từ 2 về 1 kho, hoãn khi còn 2 kho hoặc chuyến chưa chốt, Beta giữ nguyên, thử lại không tăng revision lần hai và xác minh thất bại khi runtime còn báo hạn mức cũ.

## 4. Lộ trình và nghiệm thu

| Đợt | Phạm vi triển khai | Nghiệm thu |
|---|---|---|
| 0 · Khảo sát | Rà Compose production, proxy, cơ sở dữ liệu, xác thực, worker, webhook và lưu tệp. Chọn hai khách thử nghiệm và luồng kho mẫu. | Chốt sơ đồ triển khai, đầu mối hỗ trợ, quy trình sao lưu và mục tiêu khôi phục với khách thử nghiệm. |
| 1 · Nền tảng bán gói Kho | Mẫu stack theo doanh nghiệp. Quy trình cấp mới, mời quản trị viên, nhận thanh toán thủ công, đổi gói và sao lưu. | Cấp được hai môi trường trên cùng phiên bản, thử truy cập chéo qua API, portal, token, báo cáo, tệp, webhook và worker. Khôi phục riêng một môi trường trong thử nghiệm. |
| 2 · Vận tải | Chuyến, điểm giao, bàn giao, chứng từ giao, giao lại và hoàn. Ghi số chuyến hoàn tất theo kỳ. | Chạy ca giao đủ và ca giao 8/10 kiện, xử lý đúng 2 kiện còn lại. Xác nhận lặp chỉ tính một chuyến. |
| 3 · Pro và tích hợp | Nối kết quả chuyến với bảng giá, phụ phí, đối soát và API. Phân biệt khoản thu chủ hàng với khoản trả nhà vận tải. | Chốt một kỳ thử và truy từng dòng cước về chuyến, đơn và chứng từ. Kiểm tra giới hạn quyền API theo gói. |
| 4 · Mở rộng | Tự động hóa cấp môi trường, theo dõi chi phí theo khách và đo chất lượng giao. Thử gợi ý ghép chuyến sau khi có dữ liệu. | Phát hành theo đợt, theo dõi lỗi sau nâng cấp và diễn tập khôi phục. Đo khả năng cải thiện tỷ lệ đúng hẹn hoặc chi phí chuyến. |

## 5. Backlog đầu tiên

- [ ] Kiểm kê dữ liệu và cấu hình cần cấp riêng theo doanh nghiệp, gồm token, hàng đợi, webhook và tệp đính kèm.
- [ ] Tạo mẫu triển khai lặp lại cho hai doanh nghiệp thử nghiệm, mỗi doanh nghiệp có tên miền, cấu hình và cơ sở dữ liệu riêng.
- [ ] Cấp gói WMS Kho và kiểm tra quyền tính năng tại API. Kiểm tra luồng đổi gói cả khi đồng bộ cấu hình thất bại.
- [ ] Thử sao lưu, khôi phục và nâng cấp một môi trường trong khi môi trường kia tiếp tục hoạt động.
- [ ] Bàn giao quy trình cấp khách, gia hạn, tiếp nhận sự cố và xuất dữ liệu.

Ưu tiên hoàn thành **tạo doanh nghiệp → cấp môi trường → cấp gói Kho → mời quản trị viên → kiểm tra cách ly → khôi phục thử**. Đây là điều kiện để TP Flow tiếp nhận khách trả phí bằng WMS hiện tại.

## Căn cứ trong repo

- [Cấu hình triển khai production](../docker-compose.prod.yml) và [cấu hình Compose chính](../docker-compose.yml) cho thấy các tiến trình ứng dụng và tác vụ nền nhận kết nối cơ sở dữ liệu qua cấu hình.
- [Schema](../db/schema.sql) có kho, lượt xe qua cổng, chủ hàng, người dùng portal, hợp đồng, bảng giá và sự kiện tính phí.
- [Đăng ký API](../api/app.py) có các luồng kho và portal. Phạm vi đã rà soát cho tài liệu này là cấu hình và mã nguồn liên quan. Khả năng cách ly giữa doanh nghiệp cần được kiểm chứng khi triển khai thử.

## Phase 0 · Kết quả rà soát và chuẩn bị pilot

### Hiện trạng đã xác nhận

| Hạng mục | Hiện trạng | Quyết định cho pilot |
|---|---|---|
| Compose production | Tên container cố định, PostgreSQL, API, admin và portal có cấu hình công bố cổng host ([Compose production](../docker-compose.prod.yml)). | Phase 1 chạy trên môi trường cài trực tiếp. Tùy chọn Compose sẽ có cấu hình pilot riêng, dùng tên project riêng và để proxy nhận lưu lượng. |
| Proxy | Cấu hình hiện tại dùng một hostname nội bộ, với admin và portal trên hai cổng TLS ([Nginx](../proxy/nginx.conf)). | Mỗi doanh nghiệp có hostname riêng cho admin và portal. Route API theo cùng hostname với giao diện. Proxy là điểm vào công khai. |
| Cơ sở dữ liệu và tác vụ nền | Kết nối PostgreSQL được cấu hình theo tiến trình. Compose chính có thêm dispatcher, publisher và snapshot keeper ([Compose chính](../docker-compose.yml)). | Dùng PostgreSQL, Redis và worker riêng theo project. Bật các tiến trình tích hợp theo nhu cầu của khách thử nghiệm, với tài khoản và thông tin xác thực riêng. |
| Khởi tạo | Script init áp schema và có đường dẫn in mật khẩu quản trị vào đầu ra ([script init](../scripts/init-db.py)). | Chuẩn bị bước bootstrap cho pilot có mật khẩu riêng mỗi doanh nghiệp, cấp qua kênh bảo mật và không ghi mật khẩu vào log. Đối chiếu schema và lịch migration trước khi cấp khách. |

### Hai cách triển khai Phase 1

- **Cài trực tiếp — thực hiện trước.** Tận dụng Python venv, Node.js và PostgreSQL đang cài. Chuẩn hóa cách truyền cấu hình theo từng tiến trình trước khi chạy song song. Xác minh PostgreSQL, Redis và worker theo các tính năng thực tế cần bật. Các script chạy local hiện có là điểm xuất phát. [Thiết lập local](../scripts/setup-local.ps1), [chạy API](../scripts/start-api.ps1).
- **Docker Compose — tùy chọn triển khai.** Cung cấp mẫu dùng cùng phiên bản ứng dụng, migration và quy tắc phân tách dữ liệu. Mỗi doanh nghiệp có Compose project và volume riêng. Kiểm thử mẫu trên máy đích có Docker trước khi chọn phương án này cho production.
- **Nghiệm thu chung.** Kiểm tra tạo mới hai môi trường, quyền gói Kho, cách ly cơ sở dữ liệu và tác vụ nền, sao lưu và khôi phục riêng. Kiểm thử trực tiếp có thể hoàn thành độc lập với kiểm thử Docker.

### Thứ tự thực hiện Phase 1

1. Chạy hai môi trường pilot trực tiếp trên máy đã cài, dùng dữ liệu giả. Mỗi môi trường có cổng API, cơ sở dữ liệu, tài khoản DB, khóa JWT và thư mục tệp riêng. Khi bật worker, cấu hình Redis và hàng đợi riêng. Kiểm tra định tuyến và JWT giữa hai môi trường trước khi dùng dữ liệu thật.
2. Chuẩn bị bootstrap, cấp quản trị viên và quyền gói Kho. Chạy thử nhánh nâng gói và lỗi đồng bộ quyền. Kiểm tra phạm vi truy cập qua API, portal, báo cáo, tệp và các tích hợp được bật.
3. Sao lưu một môi trường, khôi phục vào project thử độc lập và kiểm tra số liệu kho. Đo thời gian khôi phục thực tế để chốt mục tiêu sao lưu và khôi phục với khách thử nghiệm.
4. Cấp tên miền và môi trường cho hai doanh nghiệp đã chọn. Nghiệm thu luồng nhập, xuất và tồn trước khi mở bán.

### Trạng thái

Đã rà cấu hình và chọn môi trường cài trực tiếp làm đường triển khai chính cho Phase 1. Chưa chạy thử hai môi trường. Onboard khách thật cần xác nhận máy chủ đích, tên miền, hai doanh nghiệp thử nghiệm và đầu mối hỗ trợ.

## Phase 1 · Mẫu pilot WMS Kho

### Chạy trên máy cài trực tiếp

Từ thư mục gốc repo, dùng hai tên doanh nghiệp thử khác nhau. Chọn thư mục ngoài repo, thuộc tài khoản vận hành và giới hạn quyền đọc bằng ACL trên Windows. Script yêu cầu nhập mật khẩu PostgreSQL quản trị và mật khẩu quản trị WMS qua prompt. Tùy chọn `--maintenance-env` dùng cấu hình quản trị PostgreSQL đã có.

~~~powershell
$python = '.\api\.venv\Scripts\python.exe'
& $python scripts/provision-wms-pilot.py alpha --api-port 5511 --output D:/wms-pilots/alpha
& $python scripts/provision-wms-pilot.py beta --api-port 5512 --output D:/wms-pilots/beta
~~~

Mở một terminal cho mỗi tiến trình và dùng cấu hình tương ứng.

~~~powershell
& .\api\.venv\Scripts\python.exe scripts/start-wms-pilot.py D:/wms-pilots/alpha/.env
& .\api\.venv\Scripts\python.exe scripts/start-wms-pilot.py D:/wms-pilots/beta/.env
~~~

API pilot nghe trên loopback. Kiểm tra `/api/health` ở cổng tương ứng. Đăng nhập bằng tài khoản `admin` và đổi mật khẩu lần đầu. Mỗi doanh nghiệp có một role, cơ sở dữ liệu và bộ khóa riêng. PostgreSQL thu hồi quyền kết nối mặc định của PUBLIC vào từng cơ sở dữ liệu pilot. Script tạo cơ sở dữ liệu trống từ schema hiện tại và từ chối dùng lại tên đã tồn tại. Dispatcher và Celery ở trạng thái chưa bật trong cấu hình pilot.

### Giao diện local

Chạy mỗi lệnh trong terminal riêng, từ thư mục gốc repo. Ví dụ cho Alpha, sau khi đã cài phụ thuộc frontend.

~~~powershell
$env:VITE_API_PROXY = 'http://127.0.0.1:5511'
npm --prefix admin run dev -- --host 127.0.0.1 --port 5611 --strictPort
~~~

~~~powershell
$env:VITE_API_PROXY = 'http://127.0.0.1:5511'
npm --prefix portal run dev -- --host 127.0.0.1 --port 5711 --strictPort
~~~

Dùng các cổng 5512, 5612 và 5712 tương ứng cho Beta. Các cổng giao diện local dành cho thử nghiệm. Khi nghiệm thu phiên đăng nhập nhiều doanh nghiệp trong cùng một trình duyệt, dùng hostname riêng cho từng doanh nghiệp hoặc phiên trình duyệt riêng, vì cookie được phân tách theo hostname chứ không theo cổng.

### Docker Compose tùy chọn

Mẫu [Compose pilot](../docker-compose.pilot.yml) chạy API, admin và portal, kết nối tới PostgreSQL đã cấp riêng cho doanh nghiệp. Trên máy Docker, đặt `PILOT_ENV_FILE` trỏ tới bản cấu hình runtime riêng. Đổi host trong `DATABASE_URL` sang địa chỉ PostgreSQL mà container truy cập được, ví dụ `host.docker.internal` nếu PostgreSQL nằm trên host. Cấu hình PostgreSQL và firewall để giới hạn truy cập từ mạng triển khai. Dùng các cổng loopback riêng cho mỗi project.

~~~powershell
$env:PILOT_ENV_FILE = 'D:/wms-pilots/alpha/container.env'
$env:PILOT_API_PORT = '5511'
$env:PILOT_ADMIN_PORT = '5611'
$env:PILOT_PORTAL_PORT = '5711'
docker compose -p wms-alpha -f docker-compose.pilot.yml up -d --build
~~~

### Cấp gói và tăng hạn mức

Script cấp mới đặt `WMS_SERVICE_PLAN=warehouse` và `WMS_ACTIVE_WAREHOUSE_LIMIT=1`. Với pilot đã tạo trước đó, quản trị viên TP Flow thêm hai dòng này vào cấu hình runtime riêng và khởi động lại API. Gói Kho giữ các API nghiệp vụ kho và portal. API tích hợp Dockd, POS, inbound, event polling và snapshot trả mã `feature_not_in_plan`.

Hạn mức tính theo số kho đang hoạt động. API trả `warehouse_limit_reached` khi tạo hoặc kích hoạt lại một kho vượt hạn mức. Với cấu hình tĩnh, để cấp thêm kho, cập nhật hạn mức rồi khởi động lại toàn bộ tiến trình API của doanh nghiệp. Hạn mức giảm áp dụng cho các lần tạo và kích hoạt sau đó. Nếu số kho hiện tại vượt hạn mức mới, quản trị viên nghiệp vụ cần xử lý các kho đang hoạt động trước khi cấp thêm kho.

### Đồng bộ gói cho pilot chạy cục bộ

1. Trong **Quản trị dịch vụ → Thuê bao**, gán **WMS Kho** cho đúng mã doanh nghiệp. Điền **Hạn mức kho** nếu doanh nghiệp có hạn mức riêng. Để trống để dùng mặc định của gói. Lưu và kiểm tra lịch sử thay đổi.
2. Với cấu hình được cấp trước khi có đồng bộ, thêm `WMS_PILOT_TENANT=alpha` vào cấu hình riêng của tenant Alpha. Mã phải khớp cơ sở dữ liệu `wms_pilot_alpha`. Script cấp mới đã ghi mã tenant.
3. Chạy kiểm tra trước khi khởi động. Nếu kết quả đúng tenant, mã gói và hạn mức, khởi động lại tiến trình pilot với cùng lệnh và bỏ `--check-plan`.

~~~powershell
& .\api\.venv\Scripts\python.exe scripts/start-wms-pilot.py D:/wms-pilots/alpha/.env --subscriptions-db D:/wms-operator/subscriptions.sqlite3 --check-plan
~~~

Trình khởi động đọc SQLite vận hành ở chế độ chỉ đọc, lấy đúng bản ghi thuê bao và áp gói cùng hạn mức mặc định từ danh mục. Với WMS Kho, hạn mức được đồng bộ là 1 kho hoạt động và năm nhóm API tích hợp bị chặn như mô tả trên. Khi chọn đồng bộ, giá trị hạn mức tĩnh trong cấu hình được thay bằng hạn mức của gói. Tiến trình API chỉ nhận cấu hình quyền của tenant. Nếu tệp SQLite không đọc được, mã tenant lệch, hoặc thuê bao chưa có gói hợp lệ, trình khởi động báo lỗi và dừng trước khi mở API. Bản sửa gói tiếp theo có hiệu lực sau khi khởi động lại.

### Đồng bộ gói cho Docker Compose

Dùng Docker Compose v2 trên máy vận hành có quyền đọc SQLite thuê bao. Trong tệp riêng của container, đặt `WMS_PILOT_TENANT=alpha` và `DATABASE_URL` trỏ tới database `wms_pilot_alpha` qua địa chỉ mà container truy cập được.

~~~powershell
$env:PILOT_API_PORT = '5511'
$env:PILOT_ADMIN_PORT = '5611'
$env:PILOT_PORTAL_PORT = '5711'
& .\api\.venv\Scripts\python.exe scripts/start-wms-pilot.py D:/wms-pilots/alpha/container.env --subscriptions-db D:/wms-operator/subscriptions.sqlite3 --compose --check-plan
& .\api\.venv\Scripts\python.exe scripts/start-wms-pilot.py D:/wms-pilots/alpha/container.env --subscriptions-db D:/wms-operator/subscriptions.sqlite3 --compose
~~~

Lệnh dùng project `wms-alpha` theo mã tenant, áp gói qua cấu hình Compose trên máy vận hành và chờ API báo healthy. Container chỉ nhận mã tenant, mã gói và hạn mức từ lớp cấu hình bổ sung. SQLite thuê bao nằm trên máy vận hành. Nếu không đọc được gói, lệnh dừng trước khi gọi Docker và container đang chạy tiếp tục dùng cấu hình đã áp. Sau khi gán hoặc đổi gói, chạy lại lệnh để cập nhật container. Lệnh `docker compose restart` chỉ dùng lại cấu hình của container hiện tại.

Để đối chiếu gói đã gán với cấu hình của API đang chạy, dùng cùng lệnh Compose và thêm `--verify-plan`. Đặt `WMS_PILOT_VERIFY_TOKEN` trong phiên shell bằng token Admin còn hiệu lực của chính tenant. Lệnh dùng API quản trị để so sánh mã tenant, chế độ quản lý, mã gói và hạn mức đã áp trong Flask. Nếu sai lệch, lệnh trả lỗi và chỉ rõ trường cần đồng bộ. Việc đối chiếu không khởi động lại container.

Các môi trường chạy trực tiếp tệp Compose cơ sở tiếp tục dùng `WMS_SERVICE_PLAN` và `WMS_ACTIVE_WAREHOUSE_LIMIT` trong tệp runtime riêng.

### Quản trị thuê bao trong Admin WMS

Trên API thuộc môi trường vận hành TP Flow, cấu hình hai biến dưới đây rồi khởi động lại API. Với Docker, gắn thư mục dữ liệu SQLite vào API dưới dạng volume ghi được và dùng đường dẫn tuyệt đối bên trong container.

- `WMS_SAAS_DATABASE` là đường dẫn tuyệt đối tới tệp SQLite trong thư mục riêng của đội vận hành TP Flow. Để giữ dữ liệu pilot, trỏ tới tệp `subscriptions.sqlite3` đang dùng. Với môi trường mới, API tạo tệp nếu thư mục cha đã tồn tại.
- `WMS_SAAS_OPERATOR_IDS` là danh sách UUID `users.external_id` của các tài khoản Admin TP Flow được cấp quyền, phân cách bằng dấu phẩy. Tra UUID theo tài khoản đã xác minh, ví dụ `SELECT external_id FROM users WHERE username = 'admin' AND is_active IS TRUE AND role = 'ADMIN';`.

Người vận hành đăng nhập Admin WMS một lần và mở **Quản trị dịch vụ → Thuê bao**. Có thể thêm hồ sơ, cập nhật hạn gia hạn và thanh toán, xem lịch sử trước/sau. Tài khoản Admin doanh nghiệp ngoài danh sách cấp quyền bị API từ chối kể cả khi mở đường dẫn trực tiếp. Chỉ cấu hình hai biến trên API của đội vận hành TP Flow.

Trang ghi nhận thanh toán thủ công và hiển thị thuê bao đến hạn trong 7 ngày. Ngày gia hạn là ngày cuối của kỳ, tính theo giờ Việt Nam. Đặt số ngày ân hạn từ 0 đến 90 để tenant tự chuyển API sang chỉ đọc sau thời gian đó. Bỏ trống để theo dõi hạn mà vẫn cho phép thao tác. Trạng thái thanh toán phục vụ đối soát, còn ngày gia hạn xác định kỳ sử dụng.

Để kích hoạt lại, cập nhật ngày gia hạn và bỏ chọn **Kết thúc dịch vụ** nếu cần. Cờ kết thúc chặn truy cập API nghiệp vụ khi đồng bộ. Hồ sơ và lịch sử thay đổi vẫn được lưu để bàn giao dữ liệu. Đồng bộ lại cấu hình bằng trình khởi động tenant sau khi lưu. API tự xét ngày đến hạn mỗi lần truy cập dựa trên cấu hình đã đồng bộ. Sao lưu SQLite thuê bao riêng với cơ sở dữ liệu WMS của khách.

#### Email nhắc gia hạn Alpha và Beta

Tác vụ gửi một email trong khoảng 7 ngày trước hạn và một email vào đúng ngày đến hạn, tính theo giờ Việt Nam. Mỗi tenant, ngày gia hạn và mốc gửi có một bản ghi trong `subscription_reminders`. Tác vụ bỏ qua thuê bao đã kết thúc. Khi SMTP từ chối rõ ràng, lượt sau có thể thử lại khi vẫn còn trong mốc gửi. Nếu kết quả chưa rõ hoặc tiến trình dừng giữa lần gửi, tác vụ giữ trạng thái `uncertain` hoặc `sending` để vận hành đối soát với SMTP trước khi gửi lại.

Đặt `SMTP_HOST`, `SMTP_PORT` (mặc định 465, TLS), `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `WMS_REMINDER_ALPHA_TO` và `WMS_REMINDER_BETA_TO` trong tệp cấu hình riêng của đội vận hành. Mỗi tenant có một địa chỉ nhận. Dùng lệnh sau để xem ngày đến hạn và kiểm tra cấu hình trước khi bật tác vụ.

```powershell
python scripts/send-renewal-reminders.py D:/wms-operator/subscriptions.sqlite3
python scripts/send-renewal-reminders.py D:/wms-operator/subscriptions.sqlite3 --config D:/wms-operator/renewal-mail.env --check-config
.\scripts\register-renewal-reminders.ps1 -Registry D:/wms-operator/subscriptions.sqlite3 -Config D:/wms-operator/renewal-mail.env
```

Tác vụ Windows mặc định chạy lúc 09:00 theo giờ máy, dưới phiên đăng nhập của tài khoản vận hành. Với máy chủ có trình lập lịch riêng, gọi cùng lệnh Python với `--send` mỗi ngày. Job dùng sổ thuê bao của đội vận hành và hoạt động độc lập với hai API tenant.

### Sao lưu và khôi phục

Dùng `pg_dump -Fc` vào thư mục sao lưu có giới hạn quyền. Dùng `pg_restore --exit-on-error --no-owner --no-acl` vào một cơ sở dữ liệu trống do role đích sở hữu. Kiểm tra quyền CONNECT và chạy đối chiếu số liệu, tài khoản trước khi trỏ ứng dụng sang bản khôi phục. Giữ bản sao cấu hình riêng cần thiết để đọc dữ liệu đã mã hóa. Định kỳ thử khôi phục tách biệt với môi trường đang chạy.

### Phạm vi đã làm và nghiệm thu còn lại

Đã tạo hai cơ sở dữ liệu pilot có dữ liệu thử trên PostgreSQL cài trực tiếp. Đã kiểm tra API health, đăng nhập quản trị viên, PostgreSQL chặn kết nối chéo và mỗi API từ chối JWT của môi trường kia. Đã sao lưu và khôi phục thử Alpha vào một cơ sở dữ liệu riêng, rồi đối chiếu bản ghi kho và tài khoản. Mẫu Docker chưa chạy trên máy hiện tại.

Cần nghiệm thu WMS trên từng doanh nghiệp, quy trình hỗ trợ và các luồng portal, báo cáo, tệp, worker hoặc tích hợp sẽ bật. Phase 1 cần hoàn tất các mục này trước khi mở bán.
