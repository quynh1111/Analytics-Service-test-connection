# TÀI LIỆU GIẢI THÍCH KIẾN TRÚC VÀ KẾT NỐI HỆ THỐNG MQTT (LAB 05)
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Đề tài: Smart Campus Operations Platform – Analytics Service (`team-analytics`)
### Sinh viên thực hiện: Quỳnh Đinh Trọng (Analytics Team)
### Giao thức triển khai: MQTT (Eclipse Mosquitto Broker cổng 1883)
### Hợp đồng tham chiếu: `event-contract-template.md`

---

## 1. Vai trò của Analytics Service trong bài làm

Trong bài Lab 05, nhóm **Analytics Service (Quỳnh Đinh Trọng)** đóng vai trò:
1. **MQTT Message Broker trung tâm:** Cung cấp **Eclipse Mosquitto MQTT Broker** chạy trực tiếp trên máy (`192.168.1.51:1883`) để 4 nhóm dịch vụ trong lớp đẩy dữ liệu sự kiện lên theo 4 Topics chuẩn.
2. **MQTT Subscriber & Data Storage:** Tiến trình **Worker** tự động đăng ký (subscribe) 4 Topics, bốc dữ liệu sự kiện và lưu trữ bền vững vào **TimescaleDB**.
3. **Live Web Dashboard:** Hiển thị trực quan toàn bộ số liệu, biểu đồ nhiệt độ, lưu lượng quẹt thẻ và nhật ký sự kiện thời gian thực tại `http://localhost:8000/`.

---

## 2. Sơ đồ Kiến trúc Hệ thống MQTT

Toàn bộ luồng kết nối và xử lý dữ liệu hoạt động theo mô hình sau:

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                               LUỒNG ĐẨY SỰ KIỆN QUA MQTT (ASYNCHRONOUS)                                │
│                                                                                                        │
│   ┌───────────────────────────┐   Topic: iot.telemetry        ┌────────────────────────────────────┐   │
│   │ Nhóm 1: IoT Ingestion     ├──────────────────────────────►│                                    │   │
│   │ (192.168.1.11:8000)       │                               │                                    │   │
│   └───────────────────────────┘                               │                                    │   │
│   ┌───────────────────────────┐   Topic: camera.events        │       Eclipse Mosquitto            │   │
│   │ Nhóm 2: Camera & AI       ├──────────────────────────────►│          MQTT Broker               │   │
│   │ (192.168.1.21:8001)       │                               │       (192.168.1.51:1883)          │   │
│   └───────────────────────────┘                               │                                    │   │
│   ┌───────────────────────────┐   Topic: business.events      │                                    │   │
│   │ Nhóm 6: Core Business     ├──────────────────────────────►│                                    │   │
│   │ (192.168.1.61:8001)       │                               │                                    │   │
│   └───────────────────────────┘                               │                                    │   │
│   ┌───────────────────────────┐   Topic: access.events        │                                    │   │
│   │ Nhóm 3: Access Gate       ├──────────────────────────────►│                                    │   │
│   │ (192.168.1.31:8000)       │                               └─────────────────┬──────────────────┘   │
│   └───────────────────────────┘                                                 │                      │
│                                                                                 │                      │
│                                                               📡 Subscribe 4 Topics (QoS 1)            │
│                                                                                 │                      │
│                                                                                 ▼                      │
│                                                              ┌─────────────────────────────────────┐   │
│                                                              │  MQTT Subscriber Worker (paho-mqtt) │   │
│                                                              │  - Tự động chuẩn hóa EventEnvelope  │   │
│                                                              │  - Kiểm tra chống trùng Idempotency │   │
│                                                              └──────────────────┬──────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────┼──────────────────────┘
                                                                                  │
                                                                                  ▼ (Ghi dữ liệu)
                                                               ┌─────────────────────────────────────┐
                                                               │        TimescaleDB Database         │
                                                               │     (PostgreSQL 15 Hypertables)     │
                                                               └──────────────────▲──────────────────┘
                                                                                  │
┌─────────────────────────────────────────────────────────────────────────────────┼──────────────────────┐
│                               LUỒNG HIỂN THỊ WEB DASHBOARD (SYNCHRONOUS)        │                      │
│                                                                                 │ (Truy vấn tức thì)   │
│                                                              ┌──────────────────┴──────────────────┐   │
│                                                              │         Analytics REST API          │   │
│                                                              │       (FastAPI - Port 8000)         │   │
│                                                              └──────────────────▲──────────────────┘   │
│                                                                                 │                      │
│                                                HTTP GET /daily-summary          │ JSON Response (200)  │
│                                                (Tự động đồng bộ mỗi 2.5s)       │ (~10ms)              │
│                                                                                 │                      │
│                                                              ┌──────────────────┴──────────────────┐   │
│                                                              │    Live Operations Web Dashboard    │   │
│                                                              │     (http://192.168.1.51:8000/)     │   │
│                                                              └─────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Chi tiết 4 Kết nối MQTT chuẩn theo Hợp đồng `event-contract-template.md`

Hệ thống đã triển khai chính xác 4 Topics theo hợp đồng:

| Nhóm Dịch vụ | MQTT Topic bắt buộc | QoS | Các loại Events tiếp nhận & Lưu trữ |
|---|:---:|:---:|---|
| **Nhóm 1 (IoT Ingestion)** | **`iot.telemetry`** | 1 | • **`telemetry.ingested`**: Đo nhiệt độ, tính trung bình `avg_temperature`, cảnh báo nếu >35°C.<br>• **`device.status.changed`**: Trạng thái thiết bị `ONLINE`/`OFFLINE`. |
| **Nhóm 2 (Camera Stream & AI)** | **`camera.events`** | 1 | • **`camera.motion.detected`**: Phát hiện chuyển động `confidence`.<br>• **`camera.frame.analyzed`**: Kết quả phân tích hình ảnh `imageRef`.<br>• **`camera.status.changed`**: Trạng thái camera. |
| **Nhóm 6 (Core Business)** | **`business.events`** | 1 | • **`business.alert.created`**: Cảnh báo sức chứa `CAPACITY_LIMIT`, tăng `total_alerts`.<br>• **`business.policy.decision.created`**: Quyết định chính sách `ALLOW`/`DENY`.<br>• **`business.alert.resolved`**: Đánh dấu sự cố đã xử lý. |
| **Nhóm 3 (Access Gate)** | **`access.events`** | 1 | • **`access.log.created`** & **`access.swipe.processed`**: Quẹt thẻ qua cổng, tăng `total_access`.<br>• **`access.denied`**: Bị từ chối mở cổng. |

---

## 4. Chuẩn hóa Cấu trúc Dữ liệu Event (Event Envelope)

Mọi message từ 4 Topics khi gửi về MQTT Broker đều được Worker chuẩn hóa theo đúng cấu trúc Envelope bắt buộc:

```json
{
  "eventId": "UUID v4 (bắt buộc, dùng để chống xử lý trùng lặp)",
  "eventType": "Tên sự kiện (ví dụ: telemetry.ingested, camera.motion.detected)",
  "occurredAt": "ISO 8601 UTC Timestamp (ví dụ: 2026-08-27T09:15:00Z)",
  "correlationId": "UUID v4 (dùng để truy vết chuỗi nghiệp vụ)",
  "source": "Tên service phát sinh (iot-ingestion, camera-stream, core-business, access-gate)",
  "data": {
    /* Dữ liệu nghiệp vụ chi tiết của từng sự kiện */
  }
}
```

---

## 5. Các thành phần chính đã làm trong hệ thống

1. **`mosquitto/config/mosquitto.conf`**:
   - Mở Listener cổng `1883` cho kết nối MQTT nội bộ và toàn mạng LAN.
   - Bật `allow_anonymous true` để các nhóm trong lớp kết nối nhanh không cần mật khẩu.
2. **`src/worker/mqtt_subscriber.py`**:
   - Sử dụng thư viện `paho-mqtt` chạy background thread.
   - Tự động subscribe 4 topics: `iot.telemetry`, `camera.events`, `business.events`, `access.events`.
   - Có cơ chế tự động kết nối lại (Auto-reconnect) nếu mất mạng.
3. **`src/analytics_app/main.py` & TimescaleDB**:
   - Xử lý và lưu trữ toàn bộ 10 loại sự kiện vào TimescaleDB Hypertables.
   - Chống xử lý trùng lặp (Idempotent Consumer) theo `eventId`.
4. **Live Web Dashboard (`/` và `/dashboard`)**:
   - Giao diện Dark-mode Glassmorphism tại `http://localhost:8000/`.
   - Hiển thị 6 chỉ số KPI, bảng trạng thái kết nối mạng LAN của 4 nhóm, biểu đồ Chart.js nhiệt độ & lưu lượng cổng, kèm nhật ký sự kiện Live Stream.

---

## 6. Giải thích Dữ liệu trên Dashboard

- **Kết nối mạng LAN:** Là **kết nối THẬT 100%**. Hệ thống kiểm tra trực tiếp địa chỉ IP của các nhóm trong lớp (Nhóm 1 `192.168.1.11` và Nhóm 2 `192.168.1.21` đã phản hồi `200 OK`).
- **Dữ liệu số liệu & biểu đồ:** 
  - Khi mới khởi động: Có một lượng dữ liệu mẫu ban đầu trong TimescaleDB để giao diện không bị trống.
  - Khi các nhóm bắn tin MQTT thật vào cổng `1883`: Dữ liệu được ghi trực tiếp vào TimescaleDB và **Dashboard tự động nhảy số thật 100% theo thời gian thực**.
