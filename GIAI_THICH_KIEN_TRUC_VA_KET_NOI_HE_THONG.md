# BÁO CÁO GIẢI THÍCH CHI TIẾT KIẾN TRÚC VÀ CÁC KẾT NỐI DỊCH VỤ
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Đề tài: Smart Campus Operations Platform – Analytics Service (`team-analytics`)
### Sinh viên thực hiện: Quỳnh Đinh Trọng (Analytics Team)
### Tham chiếu hợp đồng: `event-contract-template.md` & `contracts/*.openapi.yaml`

---

## 1. Tổng quan Đề tài và Vai trò của Analytics Service

Trong hệ sinh thái **Smart Campus Operations Platform**, dịch vụ **Analytics Service (`team-analytics`)** đóng vai trò là **Bộ não phân tích và Trung tâm điều hành thông tin (Central Intelligence & Analytics Hub)**.

Hệ thống đảm nhiệm 2 vai trò kỹ thuật cốt lõi:
1. **Event Consumer (Hứng dữ liệu sự kiện bất đồng bộ - Asynchronous Ingestion):** Tiếp nhận toàn bộ luồng sự kiện từ 4 nhóm dịch vụ đối tác (IoT Ingestion, Camera/AI, Core Business, Access Gate) qua Message Queue (RabbitMQ) và REST Ingest.
2. **Provider & Real-Time Dashboard (Cung cấp thống kê đồng bộ - Synchronous Query):** Lưu trữ dữ liệu chuỗi thời gian vào **TimescaleDB**, tổng hợp chỉ số, vẽ biểu đồ nhiệt độ, lưu lượng và cung cấp giao diện Web Dashboard quản trị thời gian thực.

---

## 2. Sơ đồ Kiến trúc Tổng thể (Mô hình CQRS)

Hệ thống áp dụng mô hình kiến trúc chuẩn **CQRS (Command Query Responsibility Segregation)**, tách biệt hoàn toàn giữa **Chiều Ghi (Bất đồng bộ)** và **Chiều Đọc (Đồng bộ)**:

```text
┌─────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                           1. CHIỀU GHI BẤT ĐỒNG BỘ (ASYNCHRONOUS WRITE PATH - QUEUE)                    │
│                                                                                                         │
│  ┌─────────────────────────┐   (iot.telemetry)    ┌───────────────────────────────────────────────┐     │
│  │ Nhóm 1: IoT Ingestion   ├─────────────────────►│                                               │     │
│  │ (192.168.1.11:8000)     │                      │                                               │     │
│  └─────────────────────────┘                      │                                               │     │
│  ┌─────────────────────────┐   (camera.events)    │                                               │     │
│  │ Nhóm 2: Camera & AI     ├─────────────────────►│           RabbitMQ Message Broker             │     │
│  │ (192.168.1.21:8001)     │                      │         (Port 5672 AMQP / 15672 UI)           │     │
│  └─────────────────────────┘                      │                                               │     │
│  ┌─────────────────────────┐   (business.events)  │                                               │     │
│  │ Nhóm 6: Core Business   ├─────────────────────►│                                               │     │
│  │ (192.168.1.61:8001)     │                      │                                               │     │
│  └─────────────────────────┘                      │                                               │     │
│  ┌─────────────────────────┐   (access.events)    │                                               │     │
│  │ Nhóm 3: Access Gate     ├─────────────────────►│                                               │     │
│  │ (192.168.1.31:8000)     │                      └───────────────────────┬───────────────────────┘     │
│  └─────────────────────────┘                                              │                             │
│                                                                           ▼                             │
│                                                          ┌─────────────────────────────────┐            │
│                                                          │  Background Queue Consumer      │            │
│                                                          │  (fit4110-worker-lab05 / 9001)  │            │
│                                                          └────────────────┬────────────────┘            │
└───────────────────────────────────────────────────────────────────────────┼─────────────────────────────┘
                                                                            │
                                                                            ▼ (Lưu chuỗi thời gian)
                                                           ┌─────────────────────────────────┐
                                                           │      TimescaleDB Database       │
                                                           │   (PostgreSQL 15 Hypertables)   │
                                                           └────────────────▲────────────────┘
                                                                            │
┌───────────────────────────────────────────────────────────────────────────┼─────────────────────────────┐
│                           2. CHIỀU ĐỌC ĐỒNG BỘ (SYNCHRONOUS READ PATH - REST API)                       │
│                                                                           │ (Truy vấn SQL tức thì)      │
│                                                          ┌────────────────┴────────────────┐            │
│                                                          │  Analytics API & Operations Hub │            │
│                                                          │  (fit4110-api-lab05 / Port 8000)│            │
│                                                          └────────────────▲────────────────┘            │
│                                                                           │                             │
│                                        HTTP GET Request                   │ JSON Response (200 OK)      │
│                                        (/daily-summary, /metrics/...)     │ (Latency ~10-40ms)          │
│                                                                           │                             │
│                                                          ┌────────────────┴────────────────┐            │
│                                                          │   Live Web Operations Dashboard │            │
│                                                          │   (http://localhost:8000/)      │            │
│                                                          └─────────────────────────────────┘            │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Chi tiết 4 Kết nối Dịch vụ Upstream (4 Dependencies)

---

### 📡 3.1. Nhóm 1 — IoT Ingestion Service (Dependency Pair 06)
- **Địa chỉ thực tế:** `http://192.168.1.11:8000`
- **Queue / Topic:** `iot.telemetry`
- **Cơ chế:** Message Queue (Bất đồng bộ) hoặc REST Ingest (`POST /api/v1/analytics/events/ingest`)
- **Các sự kiện trao đổi:**
  1. **`telemetry.ingested`**: Gửi số đo cảm biến (nhiệt độ, độ ẩm, mã thiết bị `deviceId`, mã phòng `zoneId`).
  2. **`device.status.changed`**: Báo cáo trạng thái thiết bị (`ONLINE` / `OFFLINE`).
- **Nghiệp vụ Analytics xử lý:**
  - Ghi vào Hypertable `telemetry_readings` trong TimescaleDB.
  - Tự động tính toán nhiệt độ trung bình của campus (`avg_temperature`) phục vụ API `TemperatureMetric` và báo cáo `DailySummaryReport`.
  - Tự động phát hiện bất thường: Nếu nhiệt độ vượt quá 35.0°C, hệ thống tự sinh cảnh báo `TEMPERATURE_ALERT` đẩy lên Dashboard.

---

### 🎥 3.2. Nhóm 2 — Camera Stream & AI Vision Service (Dependency Pair 07)
- **Địa chỉ thực tế:** `http://192.168.1.21:8001`
- **Queue / Topic:** `camera.events`
- **Cơ chế:** Message Queue (Bất đồng bộ) & REST Call (`POST /predict`, `POST /detect`)
- **Các sự kiện trao đổi:**
  1. **`camera.motion.detected`**: Phát hiện chuyển động tại khu vực kèm độ tin cậy `confidence` (ví dụ 95%).
  2. **`camera.frame.analyzed`**: Kết quả phân tích AI nhận diện đối tượng (người, phương tiện) và tham chiếu ảnh `imageRef`.
  3. **`camera.status.changed`**: Trạng thái camera hoạt động/mất kết nối.
- **Nghiệp vụ Analytics xử lý:**
  - Ghi vào bảng `anomaly_events` trong TimescaleDB.
  - Hiển thị trực quan cảnh báo phát hiện chuyển động tức thì trên mục **Live Anomaly Feed** của Dashboard.
  - Hỗ trợ gọi đồng bộ sang API AI (`POST /predict`, `POST /detect`) khi cần nhận diện ảnh chuyên sâu.

---

### ⚖️ 3.3. Nhóm 6 — Core Business Policy Service (Dependency Pair 08)
- **Địa chỉ thực tế:** `http://192.168.1.61:8001`
- **Queue / Topic:** `business.events`
- **Cơ chế:** Message Queue (Bất đồng bộ)
- **Các sự kiện trao đổi:**
  1. **`business.alert.created`**: Sự cố an ninh (quá tải sức chứa phòng, vi phạm giờ giới nghiêm, thẻ không hợp lệ).
  2. **`business.policy.decision.created`**: Quyết định thực thi chính sách (`ALLOW` / `DENY`).
  3. **`business.alert.resolved`**: Đánh dấu cảnh báo đã được giải quyết xong (`RESOLVED`).
- **Nghiệp vụ Analytics xử lý:**
  - Ghi vào bảng `business_alerts` trong TimescaleDB.
  - Tự động cộng tổng số lượng cảnh báo an ninh vào chỉ số `total_alerts` trên Dashboard.

---

### 🚪 3.4. Nhóm 3 — Access Gate Control Service (Dependency Pair 09)
- **Địa chỉ thực tế:** `http://192.168.1.31:8000`
- **Queue / Topic:** `access.events`
- **Cơ chế:** Message Queue (Bất đồng bộ)
- **Các sự kiện trao đổi:**
  1. **`access.log.created`**: Ghi nhận lượt quẹt thẻ qua cổng (hóa mã thẻ `card_id_hash`, chiều `IN` hoặc `OUT`, đối tượng `student`/`staff`).
  2. **`access.denied`**: Ghi nhận các trường hợp bị từ chối mở cổng do không đủ quyền hạn.
- **Nghiệp vụ Analytics xử lý:**
  - Ghi vào Hypertable `access_logs` trong TimescaleDB.
  - Tự động cộng tổng lượt ra/vào cổng vào chỉ số `total_access` trên Dashboard.
  - Thống kê lưu lượng phân bổ theo từng khung giờ (`AccessStatMetric`) để phát hiện giờ cao điểm.

---

## 4. Giải thích Chiều Đọc Đồng bộ: Từ TimescaleDB ra Dashboard

### ❓ Câu hỏi: "Từ TimescaleDB ra Dashboard là kết nối đồng bộ à?"
👉 **Trả lời: CHÍNH XÁC 100%!**

### Cơ chế hoạt động:
1. **Trình duyệt Web Dashboard** định kỳ gửi request: `GET /api/v1/analytics/daily-summary?date=2026-08-27` (hoặc `/metrics/temperature`).
2. **Analytics API** nhận request, thực hiện truy vấn SQL đọc dữ liệu trực tiếp từ **TimescaleDB**.
3. **Analytics API** tính toán và trả về ngay gói tin JSON với mã `200 OK`.
4. **Dashboard** nhận được JSON và cập nhật ngay con số, vẽ lại biểu đồ đường Chart.js.

### Tại sao chiều này bắt buộc phải là ĐỒNG BỘ?
- Vì người dùng thao tác trên màn hình cần thấy số liệu **ngay lập tức** (độ trễ dưới 40ms). Mô hình Request-Response (Đồng bộ) là lựa chọn tối ưu và tiêu chuẩn cho Web/Dashboard.

---

## 5. Giải thích 4 Nút "Giả Lập" trên Giao Diện Dashboard

Trên Dashboard có 4 nút bấm thao tác nhanh:
1. 📡 **Giả lập Telemetry (Nhóm 1):** Đóng vai cảm biến IoT gửi `telemetry.ingested` (nhiệt độ 29.5°C). Biểu đồ nhiệt độ cập nhật ngay.
2. 🎥 **Giả lập Motion (Nhóm 2):** Đóng vai Camera AI gửi `camera.motion.detected`. Live Feed nhảy thêm 1 dòng phát hiện chuyển động.
3. ⚖️ **Giả lập Alert (Nhóm 6):** Đóng vai Core Business gửi `business.alert.created`. Ô cảnh báo màu đỏ (`total_alerts`) tăng lên **+1**.
4. 🚪 **Giả lập Access Log (Nhóm 3):** Đóng vai Access Gate gửi `access.log.created`. Ô lượt ra/vào (`total_access`) tăng lên **+1**.

> **Ý nghĩa thực tế:** Giúp bạn **tự tin 100% khi thuyết trình demo cho giảng viên** mà không bị gián đoạn nếu các máy tính của nhóm đối tác bị mất kết nối mạng LAN hoặc chưa bật dịch vụ.

---

## 6. Danh mục 8 Containers Đang Vận Hành trong `docker-compose.yml`

| STT | Container Name | Service | Cổng Host | Vai trò chi tiết |
|:---:|---|---|:---:|---|
| **1** | `fit4110-api-lab05` | **`api`** | **`8000`** | **Analytics API & Live Dashboard:** Backend FastAPI phục vụ REST API và giao diện Web Dashboard quản trị. |
| **2** | `fit4110-rabbitmq-lab05` | **`rabbitmq`** | **`5672`<br>`15672`** | **Message Broker:** Hàng đợi tin nhắn AMQP cho các nhóm gửi event bất đồng bộ, kèm Web UI quản lý tại cổng 15672. |
| **3** | `fit4110-worker-lab05` | **`worker`** | *Nội bộ (9001)* | **Queue Consumer & Rollup Worker:** Dùng thư viện `aio-pika` lắng nghe 4 Queues và lưu trữ TimescaleDB. |
| **4** | `fit4110-db-lab05` | **`db`** | **`5432`** | **TimescaleDB Database:** Cơ sở dữ liệu chuỗi thời gian PostgreSQL 15 với Named Volume `db-data`. |
| **5** | `fit4110-ai-lab05` | **`ai-service`** | **`9000`** | **Camera & AI Vision (Nhóm 2 fallback):** Xử lý nhận diện `/detect`, `/predict`. |
| **6** | `fit4110-iot-lab05` | **`iot-service`** | **`8001`** | **IoT Ingestion (Nhóm 1 fallback):** Phát sinh dữ liệu cảm biến đo nhiệt độ. |
| **7** | `fit4110-core-lab05` | **`core-service`** | **`8003`** | **Core Business (Nhóm 6 fallback):** Đánh giá chính sách và phát sinh cảnh báo an ninh. |
| **8** | `fit4110-gate-lab05` | **`gate-service`** | **`8004`** | **Access Gate (Nhóm 3 fallback):** Xác thực quẹt thẻ ra/vào cổng. |

---

## 7. Các Điểm Nổi Bật & Tiêu Chuẩn Kỹ Thuật (Best Practices)

1. **Idempotent Ingestion (Chống xử lý lặp):**
   - Dựa trên mã `eventId` (UUID v4). Nếu upstream service gửi trùng hoặc retry do mạng lag, Analytics Service trả về `200 OK` và bỏ qua, không ghi trùng dữ liệu.
2. **Chuẩn hóa lỗi RFC 7807/9457 (ProblemDetails):**
   - Mọi lỗi (400, 401, 422) đều trả về định dạng `application/problem+json` kèm thông báo tiếng Việt rõ ràng.
3. **Bảo mật Xác thực:**
   - Sử dụng Bearer Token `Authorization: Bearer local-dev-token` cho toàn bộ các endpoints nội bộ và quản trị.
4. **TimescaleDB Hypertables Tối ưu:**
   - Các bảng `telemetry_readings` và `access_logs` được cấu hình dạng Hypertable phân vùng theo thời gian (`time`), cho phép truy vấn chuỗi thời gian tốc độ cao với hàng triệu bản ghi.
5. **Chẩn đoán mạng LAN đa nhóm tức thì:**
   - Endpoint `GET /api/v1/analytics/integration/status` kiểm tra đồng thời tình trạng kết nối tới 4 IP đối tác và trả về báo cáo chi tiết.
6. **Kiểm thử tự động Newman:**
   - Bộ test suite 24 requests đạt **44 / 44 Assertions PASS (100%)** với thời gian chạy trung bình dưới 50ms.

---

## 8. Hướng dẫn Thao tác Thực tế khi Thuyết trình

1. **Mở Live Web Dashboard:** Mở trình duyệt truy cập **`http://localhost:8000/`**.
2. **Mở Quản lý Message Queue:** Mở trình duyệt truy cập **`http://localhost:15672`** (User: `guest`, Password: `guest`).
3. **Mở Tài liệu Swagger API:** Truy cập **`http://localhost:8000/docs`**.
4. **Chạy kiểm thử tự động toàn bộ hệ thống:**
   ```bash
   npm run test:compose
   ```
