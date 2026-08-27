# HƯỚNG DẪN KẾT NỐI MQTT BROKER CHO CÁC NHÓM (MQTT PLUG-A-THON INTEGRATION GUIDE)
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Đề tài: Smart Campus Operations Platform – Analytics Service (`team-analytics`)
### Tác giả: Quỳnh Đinh Trọng (Analytics Team)
### Tham chiếu Hợp đồng: `event-contract-template.md`

---

## 1. Thông tin MQTT Message Broker trên máy Analytics

Máy tính của **Analytics Service (Quỳnh Đinh Trọng)** đang chạy **MQTT Broker (Eclipse Mosquitto)** cho cả lớp kết nối đẩy dữ liệu:

- **Giao thức:** `MQTT (TCP)`
- **Địa chỉ Host:** `mqtt://<IP_MÁY_QUỲNH>` (Ví dụ: `192.168.1.xxx` hoặc `localhost` nếu test nội bộ)
- **Cổng (Port):** `1883`
- **Xác thực:** Anonymous (Không yêu cầu Username/Password)
- **Hỗ trợ WebSocket:** Cổng `9001`

---

## 2. Bảng phân bổ 4 MQTT Topics chuẩn theo hợp đồng `event-contract-template.md`

| Nhóm Dịch vụ | Tên dịch vụ | MQTT Topic bắt buộc | Danh sách các Events bắn lên Topic |
|---|---|:---:|---|
| **Nhóm 1 (IoT Ingestion)** | `iot-ingestion` | **`iot.telemetry`** | • `telemetry.ingested`<br>• `device.status.changed` |
| **Nhóm 2 (Camera Stream & AI)** | `camera-stream` | **`camera.events`** | • `camera.motion.detected`<br>• `camera.frame.analyzed`<br>• `camera.status.changed` |
| **Nhóm 6 (Core Business)** | `core-business` | **`business.events`** | • `business.alert.created`<br>• `business.policy.decision.created`<br>• `business.alert.resolved` |
| **Nhóm 3 (Access Gate)** | `access-gate` | **`access.events`** | • `access.log.created`<br>• `access.denied`<br>• `access.swipe.processed` |

---

## 3. Cấu trúc Payload chuẩn 100% theo hợp đồng cho từng nhóm

---

### 📡 3.1. Nhóm 1 (IoT Ingestion) ➔ Topic: `iot.telemetry`

#### Event 1: `telemetry.ingested` (Đo thông số cảm biến)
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

#### Event 2: `device.status.changed` (Trạng thái cảm biến)
```json
{
  "eventId": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
  "eventType": "device.status.changed",
  "occurredAt": "2026-08-27T09:20:00Z",
  "correlationId": "a2b3c4d5-e6f7-8901-abcd-234567890123",
  "source": "iot-ingestion",
  "data": {
    "deviceId": "SENSOR-001",
    "zoneId": "ROOM-101",
    "previousStatus": "ONLINE",
    "currentStatus": "OFFLINE",
    "changedAt": "2026-08-27T09:20:00Z"
  }
}
```

---

### 🎥 3.2. Nhóm 2 (Camera Stream & AI) ➔ Topic: `camera.events`

#### Event 1: `camera.motion.detected` (Phát hiện chuyển động)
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

#### Event 2: `camera.frame.analyzed` (Kết quả nhận diện hình ảnh)
```json
{
  "eventId": "770e8400-e29b-41d4-a716-446655440002",
  "eventType": "camera.frame.analyzed",
  "occurredAt": "2026-08-27T09:20:12Z",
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
    "analyzedAt": "2026-08-27T09:20:12Z"
  }
}
```

#### Event 3: `camera.status.changed` (Trạng thái camera)
```json
{
  "eventId": "880e8400-e29b-41d4-a716-446655440003",
  "eventType": "camera.status.changed",
  "occurredAt": "2026-08-27T09:25:00Z",
  "correlationId": "9f666062-a41d-63f6-c938-668877662222",
  "source": "camera-stream",
  "data": {
    "cameraId": "CAM-A101-01",
    "locationId": "A101",
    "previousStatus": "ONLINE",
    "currentStatus": "OFFLINE",
    "changedAt": "2026-08-27T09:25:00Z"
  }
}
```

---

### ⚖️ 3.3. Nhóm 6 (Core Business) ➔ Topic: `business.events`

#### Event 1: `business.alert.created` (Cảnh báo an ninh)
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

#### Event 2: `business.policy.decision.created` (Quyết định chính sách)
```json
{
  "eventId": "990f9511-f30c-52e5-b827-668877664444",
  "eventType": "business.policy.decision.created",
  "occurredAt": "2026-08-27T09:23:10Z",
  "correlationId": "bf888284-c63f-85h8-e158-880099884444",
  "source": "core-business",
  "data": {
    "decision_id": "DEC-001",
    "policy_type": "ACCESS_POLICY",
    "decision": "ALLOW",
    "location": "GATE-01",
    "subject_type": "student",
    "decided_at": "2026-08-27T09:23:10Z"
  }
}
```

#### Event 3: `business.alert.resolved` (Giải quyết cảnh báo)
```json
{
  "eventId": "aa0fa622-a41d-63f6-c938-779988775555",
  "eventType": "business.alert.resolved",
  "occurredAt": "2026-08-27T09:30:00Z",
  "correlationId": "cf999395-d74f-96i9-f269-991100995555",
  "source": "core-business",
  "data": {
    "alert_id": "ALT-001",
    "resolution_status": "RESOLVED",
    "resolved_by": "operator",
    "resolved_at": "2026-08-27T09:30:00Z"
  }
}
```

---

### 🚪 3.4. Nhóm 3 (Access Gate) ➔ Topic: `access.events`

#### Event 1: `access.log.created` (Lượt quẹt thẻ qua cổng)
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

#### Event 2: `access.denied` (Bị từ chối mở cổng)
```json
{
  "eventId": "880f9511-f30c-52e5-b827-668877663333",
  "eventType": "access.denied",
  "occurredAt": "2026-08-27T09:27:10Z",
  "correlationId": "af777173-b52e-74g7-d049-779988773333",
  "source": "access-gate",
  "data": {
    "gate_id": "GATE-01",
    "card_id_hash": "sha256:def456789012abcdef",
    "user_type": "student",
    "deny_reason": "INVALID_PERMISSION",
    "recorded_at": "2026-08-27T09:27:10Z"
  }
}
```

#### Event 3: `access.swipe.processed` (Định dạng thật từ Team Gate)
```json
{
  "event_id": "access-event-001",
  "event_type": "access.swipe.processed",
  "source_service": "team-gate",
  "uid": "04:A1:B2:C3:D4:03",
  "student_id": "SV003",
  "full_name": "Le Minh Cuong",
  "access_result": "granted",
  "reason": "uid_matched"
}
```

---

## 4. Code mẫu bằng Python (`paho-mqtt`) cho các nhóm publish tin nhắn

```python
import json
import time
import uuid
import paho.mqtt.client as mqtt

# Địa chỉ IP máy của nhóm Analytics
MQTT_HOST = "192.168.1.xxx"  # Thay bằng IP máy Quỳnh
MQTT_PORT = 1883

client = mqtt.Client()
client.connect(MQTT_HOST, MQTT_PORT, 60)

# Ví dụ Nhóm 1 bắn Telemetry
payload = {
    "eventId": str(uuid.uuid4()),
    "eventType": "telemetry.ingested",
    "occurredAt": "2026-08-27T09:30:00Z",
    "correlationId": str(uuid.uuid4()),
    "source": "iot-ingestion",
    "data": {
        "deviceId": "SENSOR-001",
        "zoneId": "ROOM-101",
        "metric": "temperature",
        "value": 29.8,
        "unit": "celsius",
        "sampledAt": "2026-08-27T09:30:00Z"
    }
}

client.publish("iot.telemetry", json.dumps(payload), qos=1)
print("✅ Đã gửi event thành công tới Analytics MQTT Broker!")
client.disconnect()
```
