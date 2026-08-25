# EVENT CONTRACT SƠ BỘ — DEPENDENCY QUEUE ASYNC

> Tài liệu này ghi nhận sơ bộ các hợp đồng sự kiện giữa **Analytics Service (Product A)** và các service cung cấp dữ liệu đầu vào trong Lab 02 & Lab 03.
> Các nội dung chi tiết về AsyncAPI, retry policy, Dead-Letter Queue, delivery guarantee, retention và partition được hoàn thiện cho hệ thống Analytics.

---

## 1. Dependency số 06 — IoT Ingestion → Analytics Service

### 1.1. Thông tin dependency

| Nội dung | Giá trị |
|---|---|
| **Dependency** | Pair 06 |
| **Producer** | IoT Ingestion (Product B) |
| **Consumer** | Analytics Service (Product A) |
| **Cơ chế** | Message Queue / Event Bus |
| **Event** | `telemetry.ingested`, `device.status.changed` |
| **Topic/Queue** | `iot.telemetry` |
| **Người ghi** | Nhóm Analytics Service (Quỳnh Đinh Trọng) |
| **Ngày** | 11/08/2026 |

### 1.2. Mục đích nghiệp vụ

IoT Ingestion phát sinh event khi nhận được telemetry từ các thiết bị cảm biến hoặc khi trạng thái của thiết bị thay đổi.

Analytics Service sử dụng các event để:
- Tiếp nhận và lưu trữ dữ liệu telemetry.
- Aggregate dữ liệu theo giờ/ngày.
- Tính toán các metric theo thiết bị hoặc khu vực.
- Theo dõi trạng thái hoạt động của thiết bị.
- Phát hiện thiết bị mất kết nối hoặc thay đổi trạng thái.
- Cung cấp dữ liệu cho Dashboard.
- Tổng hợp các chỉ số phục vụ `TemperatureMetric` và `DailySummaryReport`.

### 1.3. Event và Topic

Analytics Service cần nhận 2 loại event từ IoT Ingestion:

| Event name | Topic/Queue | Mục đích |
|---|---|---|
| `telemetry.ingested` | `iot.telemetry` | Gửi dữ liệu telemetry mới từ cảm biến |
| `device.status.changed` | `iot.telemetry` | Thông báo khi trạng thái thiết bị thay đổi |

**Quyết định của Analytics Service**: Analytics Service cần nhận cả `telemetry.ingested` và `device.status.changed` để vừa aggregate dữ liệu cảm biến, vừa theo dõi trạng thái của các thiết bị IoT.

### 1.4. Payload tối thiểu

#### 1.4.1. Event `telemetry.ingested`

Event được phát sinh khi IoT Ingestion nhận được một bản ghi telemetry từ thiết bị.

```json
{
  "eventId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "eventType": "telemetry.ingested",
  "occurredAt": "2026-08-11T09:15:00Z",
  "correlationId": "f1e2d3c4-b5a6-7890-abcd-ef1234567890",
  "source": "iot-ingestion",
  "data": {
    "deviceId": "SENSOR-001",
    "zoneId": "ZONE-A",
    "metric": "temperature",
    "value": 38.5,
    "unit": "celsius",
    "sampledAt": "2026-08-11T09:14:58Z"
  }
}
```

Analytics Service sử dụng event này để:
- Aggregate telemetry theo `deviceId`.
- Aggregate telemetry theo `zoneId`.
- Tính trung bình theo giờ/ngày.
- Tính min, max và các metric liên quan.
- Cung cấp dữ liệu cho Dashboard.

#### 1.4.2. Event `device.status.changed`

Event được phát sinh khi trạng thái của thiết bị IoT thay đổi.

```json
{
  "eventId": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
  "eventType": "device.status.changed",
  "occurredAt": "2026-08-11T09:20:00Z",
  "correlationId": "a2b3c4d5-e6f7-8901-abcd-234567890123",
  "source": "iot-ingestion",
  "data": {
    "deviceId": "SENSOR-001",
    "zoneId": "ZONE-A",
    "previousStatus": "ONLINE",
    "currentStatus": "OFFLINE",
    "changedAt": "2026-08-11T09:20:00Z"
  }
}
```

Analytics Service sử dụng event này để:
- Theo dõi trạng thái thiết bị.
- Thống kê số thiết bị ONLINE / OFFLINE.
- Xác định thiết bị mất kết nối.
- Tổng hợp trạng thái thiết bị theo khu vực.
- Phục vụ các KPI về tình trạng hệ thống IoT.

### 1.5. Khóa aggregate

Để phục vụ yêu cầu aggregate theo giờ/ngày, cần thống nhất khóa dùng để nhóm dữ liệu:

| Khóa | Ý nghĩa |
|---|---|
| `deviceId` | Xác định thiết bị phát sinh telemetry |
| `zoneId` | Xác định khu vực của thiết bị |
| `time_bucket` | Khoảng thời gian aggregate theo giờ/ngày |

Ví dụ:
```text
deviceId = SENSOR-001
zoneId   = ZONE-A
date     = 2026-08-11
hour     = 09
```

### 1.6. Ràng buộc sơ bộ

| Vấn đề | Quyết định |
|---|---|
| `eventId` bắt buộc | Có (UUID v4) |
| `eventType` bắt buộc | Có |
| `occurredAt` bắt buộc | Có |
| `correlationId` bắt buộc | Có |
| `source` bắt buộc | Có (`iot-ingestion`) |
| `deviceId` bắt buộc | Có |
| `zoneId` | Thống nhất với Provider |
| Timestamp | ISO 8601 UTC |
| value được null | Không đối với `telemetry.ingested` hợp lệ |
| Event có thể gửi trùng | Có |
| Consumer phải idempotent | Có (kiểm tra theo `eventId`) |
| Retry & Dead-Letter Queue | Theo chuẩn Lab 03 |

### 1.7. Error case / Issue cần nghĩ trước

1. Dữ liệu telemetry sai định dạng.
2. Thiếu `deviceId`, `zoneId` hoặc `correlationId`.
3. Producer và Consumer hiểu khác nhau về trạng thái ONLINE / OFFLINE.
4. Event bị gửi trùng hoặc được retry gây xử lý lặp.
5. Event đến không đúng thứ tự.
6. Consumer không xử lý được event.
7. Lỗi hoặc timeout ở downstream.

---

## 2. Dependency số 07 — Camera Stream / AI Vision → Analytics Service

### 2.1. Thông tin dependency

| Nội dung | Giá trị |
|---|---|
| **Dependency** | Pair 07 |
| **Producer** | Camera Stream / AI Vision (Product B) |
| **Consumer** | Analytics Service (Product A) |
| **Cơ chế** | Message Queue / Event Bus |
| **Event** | `camera.motion.detected`, `camera.frame.analyzed`, `camera.status.changed` |
| **Topic/Queue** | `camera.events` |
| **Người ghi** | Nhóm Analytics Service (Quỳnh Đinh Trọng) |
| **Ngày** | 11/08/2026 |

### 2.2. Mục đích nghiệp vụ

Camera Stream / AI Vision phát sinh các event liên quan đến hoạt động của camera và kết quả phân tích hình ảnh.

Analytics Service sử dụng các event để:
- Ghi nhận chuyển động được phát hiện.
- Theo dõi kết quả phân tích frame.
- Ghi nhận trạng thái hoạt động của camera.
- Thống kê số lượng motion/detection.
- Tổng hợp các sự kiện bất thường.
- Theo dõi tình trạng camera online/offline.
- Kết hợp dữ liệu camera với dữ liệu IoT, Access Gate và Core Business.
- Cung cấp dữ liệu tổng hợp cho Dashboard.

### 2.3. Event và Topic

| Event name | Topic/Queue | Mục đích |
|---|---|---|
| `camera.motion.detected` | `camera.events` | Ghi nhận chuyển động phát hiện trong khu vực |
| `camera.frame.analyzed` | `camera.events` | Kết quả phân tích AI trên frame |
| `camera.status.changed` | `camera.events` | Thay đổi trạng thái camera (ONLINE/OFFLINE) |

### 2.4. Event 1 — `camera.motion.detected`

```json
{
  "eventId": "660e8400-e29b-41d4-a716-446655440001",
  "eventType": "camera.motion.detected",
  "occurredAt": "2026-08-11T03:20:10Z",
  "correlationId": "8e555951-f30c-52e5-b827-557766551111",
  "source": "camera-stream",
  "data": {
    "cameraId": "CAM-A101-01",
    "locationId": "A101",
    "detectionId": "DET-001",
    "confidence": 0.95,
    "detectedAt": "2026-08-11T03:20:10Z"
  }
}
```

### 2.5. Event 2 — `camera.frame.analyzed`

```json
{
  "eventId": "770e8400-e29b-41d4-a716-446655440002",
  "eventType": "camera.frame.analyzed",
  "occurredAt": "2026-08-11T03:20:12Z",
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
    "analyzedAt": "2026-08-11T03:20:12Z"
  }
}
```

### 2.6. Event 3 — `camera.status.changed`

```json
{
  "eventId": "880e8400-e29b-41d4-a716-446655440003",
  "eventType": "camera.status.changed",
  "occurredAt": "2026-08-11T03:25:00Z",
  "correlationId": "9f666062-a41d-63f6-c938-668877662222",
  "source": "camera-stream",
  "data": {
    "cameraId": "CAM-A101-01",
    "locationId": "A101",
    "previousStatus": "ONLINE",
    "currentStatus": "OFFLINE",
    "changedAt": "2026-08-11T03:25:00Z"
  }
}
```

### 2.7. Ràng buộc sơ bộ

| Vấn đề | Quyết định |
|---|---|
| `eventId` bắt buộc | Có (UUID v4) |
| `eventType` bắt buộc | Có |
| `occurredAt` bắt buộc | Có |
| `correlationId` bắt buộc | Có |
| Timestamp | ISO 8601 UTC |
| `cameraId` bắt buộc | Có |
| `locationId` bắt buộc | Có |
| `detectionId` | Có đối với event liên quan detection |
| `imageRef` | Sử dụng để tham chiếu frame/ảnh lưu trữ |
| Event có thể gửi trùng | Có |
| Consumer phải idempotent | Có |

---

## 3. Dependency số 08 — Core Business → Analytics Service

### 3.1. Thông tin dependency

| Nội dung | Giá trị |
|---|---|
| **Dependency** | Pair 08 |
| **Producer** | Core Business (Product B) |
| **Consumer** | Analytics Service (Product A) |
| **Cơ chế** | Message Queue / Event Bus |
| **Event** | `business.alert.created`, `business.policy.decision.created`, `business.alert.resolved` |
| **Topic/Queue** | `business.events` |
| **Người ghi** | Nhóm Analytics Service (Quỳnh Đinh Trọng) |
| **Ngày** | 11/08/2026 |

### 3.2. Mục đích nghiệp vụ

Core Business phát sinh các event liên quan đến cảnh báo và quyết định nghiệp vụ. Analytics Service cần tiêu thụ cả ba loại event để theo dõi đầy đủ vòng đời và kết quả xử lý nghiệp vụ.

Analytics Service sử dụng các event để:
- Ghi nhận cảnh báo mới được tạo.
- Ghi nhận các quyết định policy ra/vào.
- Ghi nhận cảnh báo đã được xử lý.
- Tính toán số lượng cảnh báo phát sinh và giải quyết.
- Theo dõi trạng thái và vòng đời của cảnh báo.
- Phân tích các quyết định policy theo thời gian, khu vực và loại quyết định.
- Cung cấp dữ liệu tổng hợp cho Dashboard.

### 3.3. Event và Topic

| Event name | Topic/Queue | Mục đích |
|---|---|---|
| `business.alert.created` | `business.events` | Khi một cảnh báo mới được tạo |
| `business.policy.decision.created` | `business.events` | Khi Core Business kiểm tra policy và đưa ra quyết định |
| `business.alert.resolved` | `business.events` | Khi một cảnh báo đã được xử lý/giải quyết |

### 3.4. Payload tối thiểu

#### 3.4.1. `business.alert.created`

```json
{
  "eventId": "880e8400-e29b-41d4-a716-446655440003",
  "eventType": "business.alert.created",
  "occurredAt": "2026-08-11T03:22:00Z",
  "correlationId": "af777173-b52e-74g7-d049-779988773333",
  "source": "core-business",
  "data": {
    "alert_id": "ALT-001",
    "alert_type": "CAPACITY_LIMIT",
    "location": "BUILDING-A",
    "severity": "MEDIUM",
    "created_at": "2026-08-11T03:22:00Z"
  }
}
```

#### 3.4.2. `business.policy.decision.created`

```json
{
  "eventId": "990f9511-f30c-52e5-b827-668877664444",
  "eventType": "business.policy.decision.created",
  "occurredAt": "2026-08-11T03:23:10Z",
  "correlationId": "bf888284-c63f-85h8-e158-880099884444",
  "source": "core-business",
  "data": {
    "decision_id": "DEC-001",
    "policy_type": "ACCESS_POLICY",
    "decision": "ALLOW",
    "location": "GATE-01",
    "subject_type": "student",
    "decided_at": "2026-08-11T03:23:10Z"
  }
}
```

#### 3.4.3. `business.alert.resolved`

```json
{
  "eventId": "aa0fa622-a41d-63f6-c938-779988775555",
  "eventType": "business.alert.resolved",
  "occurredAt": "2026-08-11T03:30:00Z",
  "correlationId": "cf999395-d74f-96i9-f269-991100995555",
  "source": "core-business",
  "data": {
    "alert_id": "ALT-001",
    "resolution_status": "RESOLVED",
    "resolved_by": "operator",
    "resolved_at": "2026-08-11T03:30:00Z"
  }
}
```

### 3.5. Ràng buộc sơ bộ

| Vấn đề | Quyết định |
|---|---|
| `eventId` bắt buộc | Có (UUID v4) |
| `eventType` bắt buộc | Có |
| `occurredAt` bắt buộc | Có |
| `correlationId` bắt buộc | Có |
| `source` bắt buộc | Có (`core-business`) |
| `alert_id` bắt buộc | Có đối với `alert.created` và `alert.resolved` |
| `decision_id` bắt buộc | Có đối với `policy.decision.created` |
| `severity` | `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` |
| `decision` | `ALLOW`, `DENY` |
| `resolution_status` | `RESOLVED`, `IGNORED` |
| Consumer phải idempotent | Có |

---

## 4. Dependency số 09 — Access Gate → Analytics Service

### 4.1. Thông tin dependency

| Nội dung | Giá trị |
|---|---|
| **Dependency** | Pair 09 |
| **Producer** | Access Gate (Product B) |
| **Consumer** | Analytics Service (Product A) |
| **Cơ chế** | Message Queue / Event Bus |
| **Event** | `access.log.created`, `access.denied` |
| **Topic/Queue** | `access.events` |
| **Người ghi** | Nhóm Analytics Service (Quỳnh Đinh Trọng) |
| **Ngày** | 11/08/2026 |

### 4.2. Mục đích nghiệp vụ

Access Gate phát sinh event khi hệ thống ghi nhận hoạt động ra/vào hoặc một lượt truy cập bị từ chối.

Analytics Service sử dụng các event để:
- Ghi nhận log ra/vào.
- Thống kê lưu lượng người qua cổng theo giờ/ngày.
- Xác định các khung giờ cao điểm.
- Thống kê số lượt truy cập bị từ chối và tính tỷ lệ deny.
- Cung cấp dữ liệu cho `AccessStatMetric` và `DailySummaryReport`.

### 4.3. Event và Topic

| Event name | Topic/Queue | Mục đích |
|---|---|---|
| `access.log.created` | `access.events` | Ghi nhận hoạt động truy cập/ra vào |
| `access.denied` | `access.events` | Ghi nhận lượt truy cập bị từ chối |

### 4.4. Payload tối thiểu

#### 4.4.1. Event `access.log.created`

```json
{
  "eventId": "770e8400-e29b-41d4-a716-446655440002",
  "eventType": "access.log.created",
  "occurredAt": "2026-08-11T03:25:30Z",
  "correlationId": "9f666062-a41d-63f6-c938-668877662222",
  "source": "access-gate",
  "data": {
    "gate_id": "GATE-01",
    "direction": "IN",
    "card_id_hash": "sha256:abc123456789abcdef",
    "user_type": "student",
    "recorded_at": "2026-08-11T03:25:30Z"
  }
}
```

#### 4.4.2. Event `access.denied`

```json
{
  "eventId": "880f9511-f30c-52e5-b827-668877663333",
  "eventType": "access.denied",
  "occurredAt": "2026-08-11T03:27:10Z",
  "correlationId": "af777173-b52e-74g7-d049-779988773333",
  "source": "access-gate",
  "data": {
    "gate_id": "GATE-01",
    "card_id_hash": "sha256:def456789012abcdef",
    "user_type": "student",
    "deny_reason": "INVALID_PERMISSION",
    "recorded_at": "2026-08-11T03:27:10Z"
  }
}
```

### 4.5. Ràng buộc sơ bộ

| Vấn đề | Quyết định |
|---|---|
| `eventId` bắt buộc | Có (UUID v4) |
| `eventType` bắt buộc | Có |
| `occurredAt` bắt buộc | Có |
| `correlationId` bắt buộc | Có |
| `source` bắt buộc | Có (`access-gate`) |
| `gate_id` bắt buộc | Có |
| `direction` bắt buộc | Có (`IN`, `OUT`) |
| `card_id` | Sử dụng `card_id_hash` bảo mật |
| `deny_reason` bắt buộc | Có đối với `access.denied` |
| Consumer phải idempotent | Có |

---

# 5. Quy ước chung cho Event

Tất cả event gửi tới Analytics Service sử dụng chung một **event envelope**:

```json
{
  "eventId": "uuid",
  "eventType": "domain.event.action",
  "occurredAt": "2026-08-11T03:25:30Z",
  "correlationId": "uuid",
  "source": "service-name",
  "data": {}
}
```

### 5.1. Ý nghĩa các trường

| Field | Ý nghĩa | Bắt buộc |
|---|---|---|
| `eventId` | Định danh duy nhất của event (UUID v4) | Có |
| `eventType` | Xác định loại sự kiện nghiệp vụ | Có |
| `occurredAt` | Thời điểm event xảy ra (ISO 8601 UTC) | Có |
| `correlationId` | Liên kết event với một luồng nghiệp vụ | Có |
| `source` | Service phát sinh event | Có |
| `data` | Payload nghiệp vụ của event | Có |

### 5.2. Quy tắc xử lý

- Analytics Service phải xử lý event theo nguyên tắc **idempotent**. Sử dụng `eventId` để phát hiện event đã được xử lý và tránh tính toán trùng.
- Timestamp của event sử dụng chuẩn **ISO 8601 UTC**.
- Ngày báo cáo của Analytics Service được quy đổi theo **Asia/Ho_Chi_Minh**.

---

# 6. Tổng hợp các Dependency Queue Async

| Pair | Producer | Consumer | Event | Topic/Queue | Mục đích |
|---|---|---|---|---|---|
| **06** | IoT Ingestion | Analytics Service | `telemetry.ingested`, `device.status.changed` | `iot.telemetry` | Thu thập telemetry cảm biến |
| **07** | Camera Stream / AI Vision | Analytics Service | `camera.motion.detected`, `camera.frame.analyzed`, `camera.status.changed` | `camera.events` | Ghi nhận phát hiện chuyển động & AI frame |
| **08** | Core Business | Analytics Service | `business.alert.created`, `business.policy.decision.created`, `business.alert.resolved` | `business.events` | Thu thập cảnh báo nghiệp vụ & policy |
| **09** | Access Gate | Analytics Service | `access.log.created`, `access.denied` | `access.events` | Thu thập log ra/vào & cảnh báo từ chối |

---

# 7. Vai trò của Analytics Service

```text
IoT Ingestion ───────────────┐
                             │
Camera Stream / AI Vision ───┤
                             │
Core Business ───────────────┼──► Message Queue / Event Bus ──► Analytics Service (Consumer)
                             │                                          │
Access Gate ─────────────────┘                                          │ In-memory Aggregation & Analytics
                                                                        ▼
Dashboard App (Consumer) ◄──────────────── REST API (Provider) ─────────┘
```

- **Consumer**: Lắng nghe và tiêu thụ các events bất đồng bộ từ 4 Producer qua Message Queue / Event Bus.
- **Provider**: Cung cấp REST API đồng bộ cho Dashboard App để lấy báo cáo (`DailySummaryReport`), chỉ số nhiệt độ (`TemperatureMetric`), lưu lượng qua cổng (`AccessStatMetric`), và sự kiện bất thường (`AnomalyEvent`).
