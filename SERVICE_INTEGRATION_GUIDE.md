# HƯỚNG DẪN KẾT NỐI VÀ TÍCH HỢP ĐA DỊCH VỤ (SERVICE INTEGRATION GUIDE)
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Đề tài: Smart Campus Operations Platform – Analytics Service (`team-analytics`)
### Tác giả: Quỳnh Đinh Trọng (Analytics Team)
### Tham chiếu hợp đồng: `event-contract-template.md` & `contracts/*.openapi.yaml`

---

## 1. Tổng quan kiến trúc kết nối (Integration Architecture)

Hệ thống **Analytics Service** (Product A) đóng 2 vai trò cốt lõi trong hệ sinh thái Smart Campus:
1. **Event Consumer (Bất đồng bộ - Queue/REST Ingestion)**: Lắng nghe và tiếp nhận toàn bộ sự kiện từ 4 dịch vụ upstream (IoT, Camera/AI, Core Business, Access Gate).
2. **API Provider (Đồng bộ - REST API)**: Cung cấp dữ liệu thống kê, chỉ số chuỗi thời gian và báo cáo tổng hợp cho ứng dụng **Dashboard**.

```text
                               ┌────────────────────────────────────────────────────────┐
                               │                 class-net (Plug-a-thon)                │
                               └───────────────────────────▲────────────────────────────┘
                                                           │
┌──────────────────────────────────────────────────────────┴──────────────────────────────────────────────────────────┐
│                                             team-internal (Bridge Network)                                          │
│                                                                                                                      │
│                                           ┌────────────────────────────┐                                             │
│                                           │  analytics-service (Port 8000)│                                          │
│                                           │   (Consumer & Aggregator)  │                                             │
│                                           └──────▲──────▲──────▲───────┘                                             │
│                                                  │      │      │                                                     │
│                ┌─────────────────────────────────┼──────┼──────┼─────────────────────────────────┐                   │
│                │                                 │      │      │                                 │                   │
│                │ Events: telemetry.ingested      │      │      │ Events: access.log.created      │                   │
│                │         device.status.changed   │      │      │         access.denied           │                   │
│                │ (Pair 06: iot.telemetry)        │      │      │ (Pair 09: access.events)        │                   │
│                ▼                                 │      │      ▼                                 ▼                   │
│    ┌───────────────────────┐                     │      │ ┌───────────────────────┐ ┌─────────────────────────┐      │
│    │  iot-service (8001)   │                     │      │ │   gate-service (8004) │ │  postgres-db (5432)     │      │
│    │ (IoT Ingestion - P06) │                     │      │ │ (Access Gate - P09)   │ │ (PostgreSQL Persistent) │      │
│    └───────────────────────┘                     │      │ └───────────────────────┘ └─────────────────────────┘      │
│                                                  │      │                                                            │
│        Events: camera.motion.detected            │      │ Events: business.alert.created                             │
│                camera.frame.analyzed             │      │         business.policy.decision.created                   │
│                camera.status.changed             │      │         business.alert.resolved                            │
│        (Pair 07: camera.events)                  │      │ (Pair 08: business.events)                                 │
│                ▼                                 │      ▼                                                            │
│    ┌───────────────────────┐                     │  ┌───────────────────────┐                                        │
│    │  ai-service (9000)    │                     └──┤  core-service (8003)  │                                        │
│    │ (Camera & AI - P07)   │                        │ (Core Business - P08) │                                        │
│    └───────────────────────┘                        └───────────────────────┘                                        │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Thông tin địa chỉ & Môi trường kết nối

### 2.1. Địa chỉ dịch vụ (Hostnames & Ports)

| Dịch vụ kết nối | Hostname nội bộ (Docker Network) | Cổng Host (Localhost) | Giao thức / Endpoint chính |
|---|---|:---:|---|
| **Analytics Service** | `http://api:8000` | `http://localhost:8000` | `POST /api/v1/analytics/events/ingest`<br>`GET /api/v1/analytics/daily-summary` |
| **IoT Ingestion (Pair 06)** | `http://iot-service:8001` | `http://localhost:8001` | `POST /api/v1/iot/emit-telemetry` |
| **Camera & AI Vision (Pair 07)** | `http://ai-service:9000` | `http://localhost:9000` | `POST /predict`, `POST /detect`<br>`POST /api/v1/camera/emit-motion` |
| **Core Business (Pair 08)** | `http://core-service:8003` | `http://localhost:8003` | `POST /api/v1/policies/evaluate`<br>`POST /api/v1/business/emit-alert` |
| **Access Gate (Pair 09)** | `http://gate-service:8004` | `http://localhost:8004` | `POST /api/v1/gates/verify`<br>`POST /api/v1/gates/emit-access` |
| **PostgreSQL Database** | `db:5432` | `localhost:5432` | `postgresql://analytics_user:analyticspass@db:5432/analyticsdb` |

### 2.2. Cơ chế xác thực (Authentication)
Mọi request gửi tới Analytics Service cần đính kèm HTTP Header:
```http
Authorization: Bearer local-dev-token
```
*(Token có thể cấu hình thông qua biến môi trường `AUTH_TOKEN` trong `.env`)*

---

## 3. Quy chuẩn Event Envelope chung (Bắt buộc cho tất cả Event)

Mọi sự kiện gửi từ các dịch vụ Producer đến Analytics Service phải được đóng gói theo cấu trúc **Event Envelope** chuẩn:

```json
{
  "eventId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "eventType": "domain.event.action",
  "occurredAt": "2026-08-25T09:00:00Z",
  "correlationId": "f1e2d3c4-b5a6-7890-abcd-ef1234567890",
  "source": "service-name",
  "data": {
    "...": "payload nghiệp vụ chi tiết"
  }
}
```

### Chi tiết các trường Envelope:
- **`eventId`** (*string, UUID v4, Bắt buộc*): Mã định danh duy nhất của sự kiện. Analytics Service sử dụng trường này để đảm bảo xử lý **Idempotent** (chống xử lý lặp khi retry).
- **`eventType`** (*string, Bắt buộc*): Tên nghiệp vụ sự kiện (ví dụ: `telemetry.ingested`, `camera.motion.detected`).
- **`occurredAt`** (*string, ISO-8601 UTC, Bắt buộc*): Thời điểm phát sinh sự kiện (ví dụ: `2026-08-25T09:00:00Z`).
- **`correlationId`** (*string, UUID, Bắt buộc*): Mã truy vết luồng xử lý xuyên suốt giữa các microservices.
- **`source`** (*string, Bắt buộc*): Tên service phát sinh sự kiện (`iot-ingestion`, `camera-stream`, `core-business`, `access-gate`).
- **`data`** (*object, Bắt buộc*): Dữ liệu chi tiết của từng loại sự kiện.

---

## 4. Hướng dẫn kết nối chi tiết cho từng dịch vụ (Pair-by-Pair)

---

### 📡 4.1. Dịch vụ IoT Ingestion (Pair 06)

- **Topic Queue**: `iot.telemetry`
- **REST Ingest Endpoint**: `POST http://localhost:8000/api/v1/analytics/events/ingest`
- **Mục đích**: Gửi dữ liệu cảm biến (nhiệt độ, độ ẩm) và thông báo trạng thái thiết bị online/offline.

#### A. Sự kiện `telemetry.ingested`:
```json
{
  "eventId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "eventType": "telemetry.ingested",
  "occurredAt": "2026-08-25T09:15:00Z",
  "correlationId": "f1e2d3c4-b5a6-7890-abcd-ef1234567890",
  "source": "iot-ingestion",
  "data": {
    "deviceId": "SENSOR-001",
    "zoneId": "ROOM-101",
    "metric": "temperature",
    "value": 31.5,
    "unit": "celsius",
    "sampledAt": "2026-08-25T09:14:58Z"
  }
}
```

#### B. Sự kiện `device.status.changed`:
```json
{
  "eventId": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
  "eventType": "device.status.changed",
  "occurredAt": "2026-08-25T09:20:00Z",
  "correlationId": "a2b3c4d5-e6f7-8901-abcd-234567890123",
  "source": "iot-ingestion",
  "data": {
    "deviceId": "SENSOR-001",
    "zoneId": "ROOM-101",
    "previousStatus": "ONLINE",
    "currentStatus": "OFFLINE",
    "changedAt": "2026-08-25T09:20:00Z"
  }
}
```

#### Mã mẫu gửi từ Python:
```python
import httpx

payload = {
    "eventId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "eventType": "telemetry.ingested",
    "occurredAt": "2026-08-25T09:15:00Z",
    "correlationId": "f1e2d3c4-b5a6-7890-abcd-ef1234567890",
    "source": "iot-ingestion",
    "data": {
        "deviceId": "SENSOR-001",
        "zoneId": "ROOM-101",
        "metric": "temperature",
        "value": 31.5,
        "unit": "celsius",
        "sampledAt": "2026-08-25T09:15:00Z"
    }
}

response = httpx.post(
    "http://localhost:8000/api/v1/analytics/events/ingest",
    json=payload,
    headers={"Authorization": "Bearer local-dev-token"}
)
print(response.status_code, response.json()) # 201 Created
```

---

### 🎥 4.2. Dịch vụ Camera Stream & AI Vision (Pair 07)

- **Topic Queue**: `camera.events`
- **REST Ingest Endpoint**: `POST http://localhost:8000/api/v1/analytics/events/ingest`
- **Mục đích**: Gửi kết quả phát hiện chuyển động, phân tích hình ảnh AI để Analytics Service ghi nhận cảnh báo bất thường (`AnomalyEvent`).

#### A. Sự kiện `camera.motion.detected`:
```json
{
  "eventId": "660e8400-e29b-41d4-a716-446655440001",
  "eventType": "camera.motion.detected",
  "occurredAt": "2026-08-25T09:20:10Z",
  "correlationId": "8e555951-f30c-52e5-b827-557766551111",
  "source": "camera-stream",
  "data": {
    "cameraId": "CAM-A101-01",
    "locationId": "A101",
    "detectionId": "DET-001",
    "confidence": 0.95,
    "detectedAt": "2026-08-25T09:20:10Z"
  }
}
```

#### B. Sự kiện `camera.frame.analyzed`:
```json
{
  "eventId": "770e8400-e29b-41d4-a716-446655440002",
  "eventType": "camera.frame.analyzed",
  "occurredAt": "2026-08-25T09:20:12Z",
  "correlationId": "8e555951-f30c-52e5-b827-557766551111",
  "source": "camera-stream",
  "data": {
    "cameraId": "CAM-A101-01",
    "locationId": "A101",
    "frameId": "FRAME-001",
    "detectionId": "DET-001",
    "imageRef": "camera/A101/FRAME-001",
    "analysisResult": "NORMAL",
    "confidence": 0.92,
    "analyzedAt": "2026-08-25T09:20:12Z"
  }
}
```

---

### ⚖️ 4.3. Dịch vụ Core Business Policy (Pair 08)

- **Topic Queue**: `business.events`
- **REST Ingest Endpoint**: `POST http://localhost:8000/api/v1/analytics/events/ingest`
- **Mục đích**: Gửi các sự kiện tạo cảnh báo an ninh, quyết định phân quyền ra/vào và giải quyết cảnh báo để cập nhật `total_alerts` trong `DailySummaryReport`.

#### A. Sự kiện `business.alert.created`:
```json
{
  "eventId": "880e8400-e29b-41d4-a716-446655440003",
  "eventType": "business.alert.created",
  "occurredAt": "2026-08-25T09:22:00Z",
  "correlationId": "af777173-b52e-74g7-d049-779988773333",
  "source": "core-business",
  "data": {
    "alert_id": "ALT-001",
    "alert_type": "CAPACITY_LIMIT",
    "location": "BUILDING-A",
    "severity": "HIGH",
    "created_at": "2026-08-25T09:22:00Z"
  }
}
```

#### B. Sự kiện `business.policy.decision.created`:
```json
{
  "eventId": "990f9511-f30c-52e5-b827-668877664444",
  "eventType": "business.policy.decision.created",
  "occurredAt": "2026-08-25T09:23:10Z",
  "correlationId": "bf888284-c63f-85h8-e158-880099884444",
  "source": "core-business",
  "data": {
    "decision_id": "DEC-001",
    "policy_type": "ACCESS_POLICY",
    "decision": "ALLOW",
    "location": "GATE-01",
    "subject_type": "student",
    "decided_at": "2026-08-25T09:23:10Z"
  }
}
```

---

### 🚪 4.4. Dịch vụ Access Gate Control (Pair 09)

- **Topic Queue**: `access.events`
- **REST Ingest Endpoint**: `POST http://localhost:8000/api/v1/analytics/events/ingest`
- **Mục đích**: Ghi nhận lượt quẹt thẻ qua cổng và các trường hợp bị từ chối truy cập để cập nhật `total_access` và mật độ theo giờ `AccessStatMetric`.

#### A. Sự kiện `access.log.created`:
```json
{
  "eventId": "770e8400-e29b-41d4-a716-446655440002",
  "eventType": "access.log.created",
  "occurredAt": "2026-08-25T09:25:30Z",
  "correlationId": "9f666062-a41d-63f6-c938-668877662222",
  "source": "access-gate",
  "data": {
    "gate_id": "GATE-01",
    "direction": "IN",
    "card_id_hash": "sha256:abc123456789abcdef",
    "user_type": "student",
    "recorded_at": "2026-08-25T09:25:30Z"
  }
}
```

#### B. Sự kiện `access.denied`:
```json
{
  "eventId": "880f9511-f30c-52e5-b827-668877663333",
  "eventType": "access.denied",
  "occurredAt": "2026-08-25T09:27:10Z",
  "correlationId": "af777173-b52e-74g7-d049-779988773333",
  "source": "access-gate",
  "data": {
    "gate_id": "GATE-01",
    "card_id_hash": "sha256:def456789012abcdef",
    "user_type": "student",
    "deny_reason": "INVALID_PERMISSION",
    "recorded_at": "2026-08-25T09:27:10Z"
  }
}
```

---

### 📊 4.5. Ứng dụng Dashboard (REST API Consumer)

Dashboard kết nối trực tiếp đến Analytics Service qua các REST endpoints sau:

#### 1. Lấy báo cáo tổng quan ngày:
```http
GET /api/v1/analytics/daily-summary?date=2026-08-25
Authorization: Bearer local-dev-token
```
**Response (200 OK):**
```json
{
  "date": "2026-08-25",
  "total_access": 150,
  "total_alerts": 4,
  "avg_temperature": 28.5
}
```

#### 2. Lấy chuỗi thời gian nhiệt độ theo phòng:
```http
GET /api/v1/analytics/metrics/temperature?room_id=ROOM-101
Authorization: Bearer local-dev-token
```

#### 3. Lấy thống kê lưu lượng qua cổng theo giờ:
```http
GET /api/v1/analytics/metrics/access-stats
Authorization: Bearer local-dev-token
```

#### 4. Lấy danh sách sự kiện bất thường:
```http
GET /api/v1/analytics/metrics/events?limit=20
Authorization: Bearer local-dev-token
```

---

## 5. Xử lý lỗi theo chuẩn RFC 7807/9457 (ProblemDetails)

Khi request gặp lỗi, Analytics Service luôn trả về Content-Type `application/problem+json` với cấu trúc:

```json
{
  "type": "https://smart-campus.local/problems/400",
  "title": "Bad Request",
  "status": 400,
  "detail": "Tham số date không đúng định dạng YYYY-MM-DD.",
  "instance": "/api/v1/analytics/daily-summary"
}
```

---

## 6. Hướng dẫn kết nối mạng Plug-a-thon (`class-net`)

Khi tham gia buổi kiểm thử tích hợp chung giữa các nhóm:
1. Đảm bảo docker compose của nhóm bạn khai báo mạng `class-net`:
   ```yaml
   networks:
     class-net:
       external: true
   ```
2. Nếu gọi trực tiếp giữa các container của các nhóm khác nhau:
   - Sử dụng IP máy host hoặc tên container đã được gán trên mạng `class-net`.
   - Ví dụ: `http://<IP-HOST-ANALYTICS>:8000/api/v1/analytics/events/ingest`.
