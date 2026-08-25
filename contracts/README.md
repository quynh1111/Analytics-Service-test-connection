# TỔNG QUAN HỆ THỐNG KẾT NỐI VÀ HỢP ĐỒNG DỊCH VỤ
## Smart Campus Operations Platform – Analytics Service Ecosystem (Lab 05)

Thư mục `contracts/` chứa đầy đủ các hợp đồng dịch vụ (OpenAPI REST Contracts & Queue-Async Event Contracts) cho toàn bộ 5 dịch vụ trong hệ sinh thái **Smart Campus**.

---

## 1. Sơ đồ ma trận kết nối dịch vụ (Service Topology)

```text
                                    ┌────────────────────────┐
                                    │     Dashboard App      │
                                    │      (API Client)      │
                                    └───────────▲────────────┘
                                                │
                                                │ REST API (GET /daily-summary, /metrics/...)
                                                │ Provider: Analytics Service (Port 8000)
                                                │ Contract: analytics-service.openapi.yaml
                                                │
                                    ┌───────────┴────────────┐
                                    │   ANALYTICS SERVICE    │
                                    │      (Product A)       │
                                    └───────────▲────────────┘
                                                │
                 Queue-Async Ingestion (Event Envelope: eventId, eventType, data)
   ┌───────────────────────┬────────────────────┴──────────────────┬──────────────────────┐
   │                       │                                       │                      │
┌──┴───────────────┐ ┌─────┴─────────────────┐ ┌───────────────────┴──┐ ┌────────────────┴──┐
│   IoT Ingestion   │ │   Camera / AI Vision  │ │    Core Business    │ │    Access Gate     │
│     (Pair 06)    │ │       (Pair 07)       │ │      (Pair 08)      │ │     (Pair 09)      │
│  (Port 8001)     │ │     (Port 9000)       │ │    (Port 8003)      │ │    (Port 8004)     │
└──────────────────┘ └───────────────────────┘ └─────────────────────┘ └────────────────────┘
```

---

## 2. Danh mục đầy đủ các Hợp đồng REST API (`contracts/*.openapi.yaml`)

| File Hợp đồng | Dịch vụ | Cổng | Vai trò | Mục đích |
|---|---|:---:|---|---|
| **[`analytics-service.openapi.yaml`](file:///d:/daihoc/DichVuKetNoiVaCongNgheNenTang/FIT4110_lab05_docker_compose/contracts/analytics-service.openapi.yaml)** | **Analytics Service** | `8000` | **Provider** | Cung cấp REST API cho Dashboard (`/daily-summary`, `/metrics/temperature`, `/metrics/access-stats`, `/metrics/events`, `/events/ingest`). |
| **[`iot-ingestion.openapi.yaml`](file:///d:/daihoc/DichVuKetNoiVaCongNgheNenTang/FIT4110_lab05_docker_compose/contracts/iot-ingestion.openapi.yaml)** | **IoT Ingestion Service** | `8001` | **Producer (Pair 06)** | Nhận dữ liệu đo lường cảm biến nhiệt độ, độ ẩm (`/readings`). |
| **[`ai-vision.openapi.yaml`](file:///d:/daihoc/DichVuKetNoiVaCongNgheNenTang/FIT4110_lab05_docker_compose/contracts/ai-vision.openapi.yaml)** | **AI Vision Service** | `9000` | **Producer (Pair 07)** | Nhận diện đối tượng (người/xe) trong ảnh từ camera (`/detect`, `/predict`, `/analyze`). |
| **[`core-business.openapi.yaml`](file:///d:/daihoc/DichVuKetNoiVaCongNgheNenTang/FIT4110_lab05_docker_compose/contracts/core-business.openapi.yaml)** | **Core Business Service** | `8003` | **Producer (Pair 08)** | Đánh giá chính sách an ninh, sức chứa (`/policies/evaluate`). |
| **[`access-gate.openapi.yaml`](file:///d:/daihoc/DichVuKetNoiVaCongNgheNenTang/FIT4110_lab05_docker_compose/contracts/access-gate.openapi.yaml)** | **Access Gate Service** | `8004` | **Producer (Pair 09)** | Xác thực quẹt thẻ ra vào cổng (`/gates/verify`). |

---

## 3. Danh mục 4 Hợp đồng Bất đồng bộ (Queue-Async Event Contracts)

| Pair | Producer | Topic/Queue | Danh sách Events | Mục đích tổng hợp sang Analytics |
|---|---|---|---|---|
| **Pair 06** | IoT Ingestion | `iot.telemetry` | `telemetry.ingested`, `device.status.changed` | Tính nhiệt độ trung bình `TemperatureMetric`, theo dõi trạng thái thiết bị online/offline. |
| **Pair 07** | Camera Stream / AI Vision | `camera.events` | `camera.motion.detected`, `camera.frame.analyzed`, `camera.status.changed` | Ghi nhận chuyển động và tạo sự kiện bất thường `AnomalyEvent`. |
| **Pair 08** | Core Business | `business.events` | `business.alert.created`, `business.policy.decision.created`, `business.alert.resolved` | Tổng hợp số lượng cảnh báo `total_alerts` và vòng đời xử lý cảnh báo. |
| **Pair 09** | Access Gate | `access.events` | `access.log.created`, `access.denied` | Thống kê tổng lượt ra/vào `total_access` và mật độ theo giờ `AccessStatMetric`. |
