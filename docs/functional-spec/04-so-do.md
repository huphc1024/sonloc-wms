# 04. Sơ đồ hệ thống và nghiệp vụ

[Mục lục](README.md) · [Danh mục chức năng](01-danh-muc.md)

Sơ đồ thể hiện đường đi chính và nhánh cần kiểm thử. Tên trạng thái tiếng Anh trong sơ đồ trạng thái là mã nghiệp vụ. Sơ đồ ERD mô tả quan hệ nghiệp vụ để đọc đặc tả.

## 1. Ngữ cảnh hệ thống

```mermaid
flowchart LR
    S["Nhân viên và quản trị doanh nghiệp"]
    C["Chủ hàng"]
    O["Operator SaaS và Ops"]
    E["ERP / POS / Dockd / đối tác"]
    W["TP Flow"]
    R["Dịch vụ tuyến đường Google Routes"]
    P["Cổng thanh toán payOS"]
    N["Đích webhook và thông báo"]
    A["Nhà cung cấp LLM đã cấu hình"]
    S -->|"Điều hành và quét tại kho"| W
    C -->|"Tra cứu dữ liệu theo chủ hàng"| W
    O -->|"Cấp và quản lý môi trường"| W
    E <-->|"Dữ liệu nghiệp vụ và sự kiện"| W
    W -->|"Tọa độ khi yêu cầu tính tuyến"| R
    W <-->|"Tạo và đối soát thanh toán"| P
    W -->|"Sự kiện và cảnh báo"| N
    W -->|"Truy vấn hỗ trợ khi bật LLM"| A
```

## 2. Use case theo tác nhân

```mermaid
flowchart LR
    Admin["Admin / Giám sát"]
    Floor["Nhân viên kho và cổng"]
    Dispatch["Điều phối / Khảo sát"]
    Billing["Kế toán 3PL"]
    Customer["Chủ hàng"]
    Integration["Kỹ thuật tích hợp"]
    Ops["Operator SaaS / Ops"]
    subgraph TP["Phạm vi TP Flow"]
        direction TB
        U1(["UC-01–04, 10–16, 28, 39<br/>Phiên, danh mục, tồn, quyền, audit"])
        U2(["UC-05–09, 17–19<br/>Nhập, cất, soạn, xuất, trả, cổng"])
        U3(["UC-20–24<br/>Chuyến giao, cước, chấm công, khảo sát"])
        U4(["UC-25–27<br/>Hợp đồng, thuê và hóa đơn 3PL"])
        U5(["UC-29–30<br/>Portal theo chủ hàng"])
        U6(["UC-31–34<br/>Đồng bộ, sự kiện, cảnh báo và trợ lý"])
        U7(["UC-35–38<br/>Cấp tenant, gói, gia hạn và phục hồi"])
    end
    Admin --> U1 & U2 & U3 & U6
    Floor --> U2 & U3
    Dispatch --> U3
    Billing --> U4
    Customer --> U5
    Integration --> U6
    Ops --> U7
```

## 3. Thành phần và phạm vi dữ liệu

```mermaid
flowchart TB
    UI["Admin React/Vite"]
    M["Mobile React Native/Expo"]
    P["Portal React/Vite"]
    X["Hệ thống tích hợp"]
    F["Flask API tenant"]
    DB[("PostgreSQL tenant")]
    Q["Celery và Redis theo triển khai"]
    D["Tiến trình phát/giao webhook"]
    O["API console operator"]
    S[("SQLite sổ SaaS")]
    H["CLI Ops trên host được cấp quyền"]
    UI --> F
    M --> F
    P -->|"Phiên portal"| F
    X -->|"API và scope tích hợp"| F
    F --> DB
    F --> Q
    Q --> DB
    D <-->|"Event và trạng thái giao"| DB
    D --> X
    O --> S
    H -->|"Cấp và kiểm môi trường"| F
    H -->|"Cấp và sao lưu DB"| DB
    H -->|"Ghi kết quả vận hành"| S
```

## 4. Kiểm tra quyền theo loại truy cập

```mermaid
flowchart TD
    A["Yêu cầu API"] --> B{"Kênh truy cập"}
    B -->|"Nhân viên"| C["Xác thực phiên nhân viên"]
    B -->|"Portal"| D["Xác thực phiên portal"]
    B -->|"Tích hợp"| E["Xác thực token của endpoint"]
    C --> F["Kiểm role, trang hoặc chức năng và kho"]
    D --> G["Kiểm feature và giới hạn customer_id"]
    E --> H["Kiểm scope và ràng buộc chủ hàng nếu có"]
    F --> I{"Đủ điều kiện?"}
    G --> I
    H --> I
    I -->|Có| J["Đọc hoặc ghi trong phạm vi được cấp"]
    I -->|Không| K["Từ chối hoặc loại dữ liệu ngoài phạm vi"]
```

## 5. Hoạt động nhận và cất hàng · UC-05–07, UC-19

```mermaid
flowchart TD
    A["PO sẵn sàng, lượt xe nếu có"] --> B["Quét PO và SKU, nhập số lượng và lô"]
    B --> C{"Dữ liệu nhận hợp lệ?"}
    C -->|Không| D["Xử lý sai PO, SKU, pallet hoặc HSD"] --> B
    C -->|Có| E["Ghi receipt và tồn staging"]
    E --> F["Chọn hàng hoặc pallet chờ cất"]
    F --> G["Xem gợi ý, quét bin đích và pallet nếu cần"]
    G --> H{"Bin, pallet và số lượng hợp lệ?"}
    H -->|Không| G
    H -->|Có| I["Chuyển tồn sang bin đích"]
    I --> J["Kiểm tồn và tiến độ PO"]
```

## 6. Trình tự SO, soạn, đóng và xuất · UC-08–09, UC-17

```mermaid
sequenceDiagram
    actor S as Giám sát
    actor P as Nhân viên kho
    participant API as API tenant
    participant DB as PostgreSQL
    S->>API: Rà SO và đưa vào hàng đợi nếu đủ điều kiện
    P->>API: Nhận batch hoặc wave
    API->>DB: Đọc tồn có thể phân bổ và tạo tác vụ
    API-->>P: Trả bin, SKU, pallet và số cần lấy
    loop Từng tác vụ
        P->>API: Quét và xác nhận số lấy hoặc lấy thiếu
        API->>DB: Cập nhật tiến độ tác vụ và đơn
    end
    P->>API: Hoàn tất batch
    alt Lấy thiếu cần xử lý
        S->>API: Rà và xử lý phần thiếu theo quyền
    end
    P->>API: Xác minh hàng đóng và hoàn tất pack
    P->>API: Xác nhận ship với carrier hoặc phương thức nhận
    API->>DB: Ghi fulfillment và cập nhật tồn, trạng thái
    API-->>P: Kết quả xuất hàng
```

## 7. Vòng đời xuất hàng · UC-08–09, UC-17–18

Các nhãn tiếng Việt nhóm theo giai đoạn nghiệp vụ. Từng lệnh chuyển trạng thái vẫn chịu quy tắc của chứng từ nguồn.

```mermaid
stateDiagram-v2
    state "Đơn mở và đủ điều kiện" as Open
    state "Đang soạn" as Picking
    state "Đã soạn" as Picked
    state "Rà phần lấy thiếu" as Short
    state "Đã đóng" as Packed
    state "Đã xuất" as Shipped
    state "Xử lý RMA theo chứng từ" as Returns
    state "Hủy theo điều kiện" as Cancelled
    [*] --> Open
    Open --> Picking
    Open --> Cancelled
    Picking --> Short
    Picking --> Picked
    Short --> Picking: Tiếp tục lấy
    Short --> Picked: Duyệt xử lý phần thực lấy
    Picked --> Packed
    Packed --> Shipped
    Shipped --> Returns: Có yêu cầu trả
```

## 8. Kiểm kê và điều chỉnh · UC-11–13

```mermaid
sequenceDiagram
    actor Q as Người duyệt
    actor N as Nhân viên đếm
    participant API as API kho
    participant DB as Tồn và chứng từ
    Q->>API: Tạo phiên theo kho hoặc vị trí
    N->>API: Gửi số thực đếm
    API->>DB: Lưu dòng kiểm kê và chênh lệch
    Q->>API: Xem chênh lệch và gửi quyết định
    alt Đủ điều kiện ghi nhận
        API->>DB: Cập nhật tồn theo quyết định và lưu dấu vết
    else Sai trạng thái hoặc dữ liệu cần rà
        API-->>Q: Phản hồi để đối soát lại
    end
```

## 9. Quyết định chuyển bin, chuyển trực tiếp hoặc TO · UC-14–15

```mermaid
flowchart TD
    A["Xác định hàng và vị trí nguồn"] --> B{"Kiểu chuyển"}
    B -->|Cùng kho| C["Quét bin đích và xác nhận chuyển bin"]
    B -->|Trực tiếp giữa hai kho| D["Kiểm hai kho và ghi chuyển trực tiếp"]
    B -->|Theo lệnh TO| E["Tạo TO và soạn theo đợt"]
    E --> F{"Cách xử lý TO"}
    F -->|Legacy| G{"Duyệt đợt?"}
    G -->|Có| H["Ghi chuyển tồn"]
    G -->|Không| I["Soạn lại hoặc short-close nếu đủ điều kiện"]
    F -->|Tích hợp nhận từng phần| J["Ghi số thực nhận và ngoại lệ"]
    C --> K["Đối chiếu nguồn và đích"]
    D --> K
    H --> K
    J --> K
    K --> L["Kết thúc khi chứng từ đủ điều kiện"]
```

## 10. Chuyến giao và chốt cước · UC-20–22

```mermaid
stateDiagram-v2
    [*] --> draft: Chọn đơn thủ công hoặc nhóm ghép hợp lệ
    draft --> dispatched: Điều phối xuất phát
    dispatched --> dispatched: Ghi từng lần giao hoặc xử lý giao lại
    dispatched --> delivered: Hoàn tất giao theo điều kiện
    delivered --> settled: Đối soát và chốt cước
```

```mermaid
sequenceDiagram
    actor D as Điều phối
    participant A as API chuyến giao
    participant R as Google Routes tùy cấu hình
    participant DB as Dữ liệu đơn và chuyến
    D->>A: Khai báo kiện, kg, m³, ngày, vùng, khung giờ
    D->>A: Tìm nhóm theo giới hạn xe
    A->>DB: Lọc đơn đủ điều kiện và kiểm phần giao nhau
    A-->>D: Trả nhóm khả thi để xem lại
    opt Yêu cầu tính đường bộ
        D->>A: Gửi tọa độ theo thứ tự đã xếp
        A->>R: Tính tuyến trên thứ tự đã gửi
        R-->>A: Hình học, km và thời gian ước tính
        A-->>D: Hiển thị tuyến xem trước
    end
    D->>A: Xác nhận tạo chuyến
    A->>DB: Kiểm lại nhóm, điều kiện đơn, tải và thứ tự
    A-->>D: Chuyến nháp hoặc yêu cầu làm mới dữ liệu
```

## 11. Chấm công · UC-23

```mermaid
sequenceDiagram
    actor Q as Quản lý kho
    actor N as Nhân viên
    participant A as API chấm công
    participant DB as Bảng ca và công
    Q->>A: Tạo ca và mở QR theo kho
    A-->>Q: QR ngắn hạn theo ca
    N->>A: Quét, đăng nhập nếu cần và xác nhận thao tác
    A->>DB: Kiểm QR, quyền kho, cửa sổ và ca đang mở
    alt Hợp lệ
        A->>DB: Ghi giờ vào hoặc ra theo đồng hồ máy chủ
        A-->>N: Trả giờ đã ghi, giữ nguyên nếu gửi lại
    else Hết hạn hoặc không đủ điều kiện
        A-->>N: Phản hồi lỗi, quét lại nếu mã hết hạn
    end
    Q->>A: Rà hoặc chỉnh công có lý do
    A->>DB: Lưu lịch sử chỉnh
```

## 12. Lập hóa đơn phí 3PL · UC-25–27, UC-30

```mermaid
flowchart LR
    A["Chủ hàng, hợp đồng, biểu giá"] --> D["Đối chiếu phí thuộc kỳ"]
    B["Nhận, pick, xe và phí lưu theo lịch"] --> D
    C["Tiền thuê kho, khu hoặc pallet"] --> D
    D --> E["Lập hóa đơn và kiểm dòng phí"]
    E --> F["Xem PDF và phát hành"]
    F --> G["Chủ hàng xem hóa đơn theo quyền Portal"]
```

## 13. ERP, sự kiện và webhook · UC-31–33

```mermaid
sequenceDiagram
    participant ERP as ERP hoặc đối tác
    participant API as API tenant
    participant DB as Chứng từ và luồng sự kiện
    participant W as Dispatcher webhook
    participant R as Hệ thống nhận
    ERP->>API: Gửi dữ liệu với scope và khóa nghiệp vụ
    API->>DB: Kiểm mapping và ghi nhận nếu hợp lệ
    API-->>ERP: Trả kết quả tiếp nhận
    opt Đọc theo con trỏ hoặc snapshot
        ERP->>API: Yêu cầu dữ liệu theo phạm vi
        API-->>ERP: Trang dữ liệu hoặc sự kiện
    end
    W->>DB: Lấy sự kiện giao cho đăng ký phù hợp
    W->>R: Gửi webhook
    alt Đích xác nhận
        W->>DB: Ghi đã giao
    else Giao lỗi
        W->>DB: Ghi lỗi, thử lại hoặc đưa vào DLQ theo chính sách
    end
```

## 14. Cấp tenant và vận hành thuê bao · UC-35–38

```mermaid
flowchart TD
    A["Operator tạo yêu cầu cấp tenant"] --> B["Sổ ghi môi trường và thuê bao"]
    B --> C["Ops cấp DB và Admin riêng"]
    C --> D["Admin đổi mật khẩu, API tenant sẵn sàng"]
    D --> E{"Xác minh đúng mã, DB, gói và hạn mức?"}
    E -->|Không| F["Xử lý và xác minh lại"] --> E
    E -->|Có| G["Bàn giao và ghi mốc vận hành"]
    G --> H["Theo dõi runtime và sao lưu đã xác minh"]
    G --> I["Kiểm kỳ, giá và căn cứ gia hạn"]
    I --> J["Tạo yêu cầu và đối soát thanh toán"]
    J --> K["Cập nhật thuê bao theo kết quả"]
```

## 15. ERD nghiệp vụ kho

```mermaid
erDiagram
    WAREHOUSES ||--o{ ZONES : co
    ZONES ||--o{ RACKS : co
    WAREHOUSES ||--o{ BINS : thuoc
    CUSTOMERS o|--o{ ITEMS : so_huu
    ITEMS ||--o{ INVENTORY : co
    BINS ||--o{ INVENTORY : chua
    PALLETS o|--o{ INVENTORY : gom
    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_LINES : chi_tiet
    PURCHASE_ORDER_LINES ||--o{ ITEM_RECEIPTS : nhan
    SALES_ORDERS ||--o{ SALES_ORDER_LINES : chi_tiet
    SALES_ORDERS ||--o{ ITEM_FULFILLMENTS : xuat
    PICK_BATCHES ||--o{ PICK_TASKS : gom
    PICK_BATCHES ||--o{ PICK_BATCH_ORDERS : gan
    SALES_ORDERS ||--o{ PICK_BATCH_ORDERS : tham_gia
    TRANSFER_ORDERS ||--o{ TRANSFER_ORDER_LINES : gom
    CYCLE_COUNTS ||--o{ CYCLE_COUNT_LINES : gom
```

## 16. ERD dịch vụ và hồ sơ đối soát

```mermaid
erDiagram
    CUSTOMERS ||--o{ CUSTOMER_USERS : cap
    CUSTOMER_USERS ||--o{ CUSTOMER_USER_PERMISSIONS : co
    CUSTOMERS ||--o{ CUSTOMER_CONTRACTS : ky
    CUSTOMER_CONTRACTS ||--o{ BILLING_RENTALS : ap_dung
    CUSTOMERS ||--o{ BILLING_EVENTS : phat_sinh
    CUSTOMERS ||--o{ BILLING_INVOICES : lap
    BILLING_INVOICES ||--o{ BILLING_INVOICE_LINES : tong_hop
    DELIVERY_TRIPS ||--o{ DELIVERY_STOPS : co
    DELIVERY_STOPS ||--o{ DELIVERY_ATTEMPTS : ghi_nhan
    WAREHOUSES ||--o{ ATTENDANCE_SHIFTS : lap
    ATTENDANCE_SHIFTS ||--o{ ATTENDANCE_ENTRIES : ghi
    USERS ||--o{ ATTENDANCE_ENTRIES : cham_cong
    WEBHOOK_SUBSCRIPTIONS ||--o{ WEBHOOK_DELIVERIES : theo_doi
```

Tham chiếu triển khai: `db/schema.sql`, `api/app.py`, [Deployment](../deployment.md), [Transfer Orders](../transfer-orders.md), [API Reference](../api-reference.md).
