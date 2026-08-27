# HƯỚNG DẪN KẾT NỐI VÀ TÍCH HỢP ĐA DỊCH VỤ (PLUG-A-THON INTEGRATION GUIDE)
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Đề tài: Smart Campus Operations Platform – Analytics Service (`team-analytics`)
### Tác giả: Quỳnh Đinh Trọng (Analytics Team)
### Tham chiếu: `event-contract-template.md` & `contracts/*.openapi.yaml`

---

## 1. Bảng phân bổ địa chỉ IP & Cổng kết nối giữa các nhóm

| Nhóm Dịch vụ | Tên dịch vụ | Địa chỉ IP & Cổng thực tế | Endpoint tiếp nhận sự kiện / Healthcheck |
|---|---|:---:|---|
| **Analytics Service (Nhóm bạn)** | **`team-analytics`** | **`http://<IP_MÁY_BẠN>:8000`** | `POST /api/v1/analytics/events/ingest`<br>`GET /api/v1/analytics/daily-summary` |
| **Nhóm 1 (IoT Ingestion)** | `iot-ingestion` | **`http://192.168.1.11:8000`** | `POST /api/v1/iot/emit-telemetry`<br>`GET /health` |
| **Nhóm 2 (Camera Stream & AI)** | `camera-stream` | **`http://192.168.1.21:8001`** | `POST /predict`, `POST /detect`<br>`POST /api/v1/camera/emit-motion`<br>`GET /health` |
| **Nhóm 3 (Access Gate)** | `access-gate` | **`http://192.168.1.31:8000`** | `POST /api/v1/gates/verify`<br>`POST /api/v1/gates/emit-access`<br>`GET /health` |
| **Nhóm 6 (Core Business)** | `core-business` | **`http://192.168.1.61:8001`** | `POST /api/v1/policies/evaluate`<br>`POST /api/v1/business/emit-alert`<br>`GET /health` |

---

## 2. API kiểm tra chẩn đoán kết nối nhanh giữa 4 nhóm

Analytics Service cung cấp endpoint chẩn đoán thời gian thực để kiểm tra kết nối với 4 nhóm:

```http
GET http://localhost:8000/api/v1/analytics/integration/status
Authorization: Bearer local-dev-token
```

### Kết quả trả về mẫu:
```json
{
  "timestamp": "2026-08-27T06:55:45.668239+00:00",
  "summary": {
    "total_services": 4,
    "connected_services": 1,
    "offline_services": 3
  },
  "endpoints": {
    "nhom_6_core": "http://192.168.1.61:8001",
    "nhom_2_camera": "http://192.168.1.21:8001",
    "nhom_3_gate": "http://192.168.1.31:8000",
    "nhom_1_iot": "http://192.168.1.11:8000"
  },
  "details": [
    {
      "name": "Nhóm 2 - Camera Stream & AI",
      "url": "http://192.168.1.21:8001",
      "connected": true,
      "status_code": 200,
      "latency_ms": 143.1,
      "response": { "status": "ok", "service": "camera-stream-service" }
    }
  ]
}
```

---

## 3. Hướng dẫn các nhóm (1, 2, 3, 6) bắn sự kiện sang Analytics Service

Mọi nhóm gửi sự kiện sang Analytics Service qua endpoint:
- **URL:** `POST http://<IP_MÁY_BẠN>:8000/api/v1/analytics/events/ingest`
- **Header:** `Authorization: Bearer local-dev-token`
- **Content-Type:** `application/json`

### 3.1. Nhóm 1 (IoT Ingestion - `192.168.1.11:8000`):
```json
{
  "eventId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "eventType": "telemetry.ingested",
  "occurredAt": "2026-08-27T09:15:00Z",
  "correlationId": "f1e2d3c4-b5a6-7890-abcd-ef1234567890",
  "source": "iot-ingestion",
  "data": {
    "deviceId": "SENSOR-001",
    "zoneId": "ROOM-101",
    "metric": "temperature",
    "value": 31.5,
    "unit": "celsius",
    "sampledAt": "2026-08-27T09:14:58Z"
  }
}
```

### 3.2. Nhóm 2 (Camera Stream & AI - `192.168.1.21:8001`):
```json
{
  "eventId": "660e8400-e29b-41d4-a716-446655440001",
  "eventType": "camera.motion.detected",
  "occurredAt": "2026-08-27T09:20:10Z",
  "correlationId": "8e555951-f30c-52e5-b827-557766551111",
  "source": "camera-stream",
  "data": {
    "cameraId": "CAM-A101-01",
    "locationId": "A101",
    "detectionId": "DET-001",
    "confidence": 0.95,
    "detectedAt": "2026-08-27T09:20:10Z"
  }
}
```

### 3.3. Nhóm 6 (Core Business - `192.168.1.61:8001`):
```json
{
  "eventId": "880e8400-e29b-41d4-a716-446655440003",
  "eventType": "business.alert.created",
  "occurredAt": "2026-08-27T09:22:00Z",
  "correlationId": "af777173-b52e-74g7-d049-779988773333",
  "source": "core-business",
  "data": {
    "alert_id": "ALT-001",
    "alert_type": "CAPACITY_LIMIT",
    "location": "BUILDING-A",
    "severity": "HIGH",
    "created_at": "2026-08-27T09:22:00Z"
  }
}
```

### 3.4. Nhóm 3 (Access Gate - `192.168.1.31:8000`):
```json
{
  "eventId": "770e8400-e29b-41d4-a716-446655440002",
  "eventType": "access.log.created",
  "occurredAt": "2026-08-27T09:25:30Z",
  "correlationId": "9f666062-a41d-63f6-c938-668877662222",
  "source": "access-gate",
  "data": {
    "gate_id": "GATE-01",
    "direction": "IN",
    "card_id_hash": "sha256:abc123456789abcdef",
    "user_type": "student",
    "recorded_at": "2026-08-27T09:25:30Z"
  }
}
```

---

## 4. Lệnh kiểm thử toàn diện
```bash
# 1. Kiểm tra trạng thái kết nối tới 4 nhóm
curl -H "Authorization: Bearer local-dev-token" http://localhost:8000/api/v1/analytics/integration/status

# 2. Chạy bộ kiểm thử tự động Newman
npm run test:compose
```
