# HƯỚNG DẪN CHẠY VÀ VẬN HÀNH TOÀN BỘ HỆ SINH THÁI ANALYTICS SERVICE (LAB 05)
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Đề tài: Smart Campus Operations Platform – Analytics Service (`team-analytics`)
### Nhóm thực hiện: Quỳnh Đinh Trọng (Analytics Team)
### GitHub Repository: [https://github.com/quynh1111/Analytics-Service-test-connection.git](https://github.com/quynh1111/Analytics-Service-test-connection.git)

---

Tài liệu này hướng dẫn chi tiết các bạn trong nhóm hoặc đồng nghiệp cách clone mã nguồn từ GitHub về máy và khởi động toàn bộ hệ sinh thái **Analytics Service, TimescaleDB, MQTT Broker, RabbitMQ, Background Worker và Live Web Dashboard** chỉ trong 3 bước đơn giản.

---

## 1. Yêu cầu môi trường (Prerequisites)

Máy tính của bạn cần cài đặt sẵn:
- **Docker Desktop** (Đang bật và chạy bình thường).
- **Git** (để clone mã nguồn).
- **Node.js & npm** *(Tùy chọn: chỉ cần nếu muốn chạy kiểm thử tự động Newman)*.

---

## 2. Hướng dẫn khởi động nhanh (Quickstart trong 3 bước)

### 📥 Bước 1: Clone Repository về máy
Mở Terminal / PowerShell / Git Bash và chạy:
```bash
git clone https://github.com/quynh1111/Analytics-Service-test-connection.git
cd Analytics-Service-test-connection
```

---

### ⚙️ Bước 2: Tạo file cấu hình môi trường `.env`
Sao chép cấu hình mẫu từ `.env.example`:
```bash
# Trên Windows PowerShell:
Copy-Item .env.example .env

# Trên Windows Command Prompt (CMD):
copy .env.example .env

# Trên Linux / macOS / Git Bash:
cp .env.example .env
```

---

### 🚀 Bước 3: Khởi động toàn bộ 9 Containers bằng Docker Compose
```bash
docker compose up -d --build
```

> 💡 **Cơ chế hoạt động:** Docker Compose sẽ tự động:
> 1. Kéo và khởi động **TimescaleDB** (PostgreSQL 15), **Mosquitto MQTT Broker** (Cổng 1883), và **RabbitMQ** (Cổng 5672/15672).
> 2. Build Docker images cho **Analytics API**, **Background Worker** và 4 Producer fallbacks.
> 3. Tự động liên kết mạng nội bộ `team-internal` và mạng kết nối lớp `class-net`.
> 4. Chạy các kiểm tra `healthcheck` đảm bảo toàn bộ hệ thống ở trạng thái `Healthy`.

---

## 3. Danh sách các địa chỉ truy cập & Giao diện

Sau khi chạy xong lệnh ở Bước 3, bạn mở trình duyệt truy cập:

| Giao diện / Dịch vụ | Địa chỉ URL | Mô tả chức năng |
|---|---|---|
| 📊 **Live Web Operations Dashboard** | **`http://localhost:8000/`** | Giao diện điều hành trực quan: Giám sát nhiệt độ, lưu lượng quẹt thẻ, cảnh báo an ninh và nút bấm test nhanh. |
| 🔌 **Interactive API Docs (Swagger UI)** | **`http://localhost:8000/docs`** | Thử nghiệm trực tiếp các REST API của Analytics Service. |
| 📡 **MQTT Message Broker** | **`localhost:1883`** | Cổng nhận sự kiện MQTT từ 4 nhóm trong lớp. |
| 📬 **RabbitMQ Management Dashboard** | **`http://localhost:15672`** | User: **`guest`** / Pass: **`guest`**<br>Xem hàng đợi tin nhắn AMQP. |
| 🗄️ **TimescaleDB Database** | **`localhost:5432`** | User: `analytics_user`<br>Pass: `analyticspass`<br>Database: `analyticsdb` |

---

## 4. Danh sách 9 Containers trong hệ sinh thái

| Container Name | Service | Cổng Host | Vai trò |
|---|---|:---:|---|
| **`fit4110-api-lab05`** | **`api`** | `8000` | Analytics API & Live Web Dashboard. |
| **`fit4110-mqtt-lab05`** | **`mqtt-broker`** | `1883` | Eclipse Mosquitto MQTT Broker cho toàn lớp đẩy dữ liệu. |
| **`fit4110-rabbitmq-lab05`** | **`rabbitmq`** | `5672`, `15672` | RabbitMQ AMQP Message Broker & Management UI. |
| **`fit4110-worker-lab05`** | **`worker`** | *Nội bộ* | Lắng nghe cả 4 MQTT Topics & 4 RabbitMQ Queues ➔ Ghi vào TimescaleDB. |
| **`fit4110-db-lab05`** | **`db`** | `5432` | TimescaleDB lưu trữ chuỗi thời gian bền vững (`db-data`). |
| **`fit4110-ai-lab05`** | **`ai-service`** | `9000` | Nhóm 2 - Camera Stream & AI Vision (Mock/Fallback). |
| **`fit4110-iot-lab05`** | **`iot-service`** | `8001` | Nhóm 1 - IoT Ingestion (Mock/Fallback). |
| **`fit4110-core-lab05`** | **`core-service`** | `8003` | Nhóm 6 - Core Business (Mock/Fallback). |
| **`fit4110-gate-lab05`** | **`gate-service`** | `8004` | Nhóm 3 - Access Gate (Mock/Fallback). |

---

## 5. Hướng dẫn các nhóm trong lớp đẩy dữ liệu vào máy bạn

### Cách 1: Bắn qua MQTT (Khuyên dùng - Cổng 1883)
Các nhóm kết nối tới: **`mqtt://<IP_MÁY_BẠN>:1883`** (Anonymous, không cần password):
- **Nhóm 1 (IoT Ingestion):** Publish vào Topic **`iot.telemetry`**
- **Nhóm 2 (Camera Stream & AI):** Publish vào Topic **`camera.events`**
- **Nhóm 6 (Core Business):** Publish vào Topic **`business.events`**
- **Nhóm 3 (Access Gate):** Publish vào Topic **`access.events`**

### Cách 2: Bắn qua REST API trực tiếp
- **URL:** `POST http://<IP_MÁY_BẠN>:8000/api/v1/analytics/events/ingest`
- **Header:** `Authorization: Bearer local-dev-token`
- **Header:** `Content-Type: application/json`

---

## 6. Kiểm tra sức khỏe & Chạy kiểm thử tự động Newman

### 6.1. Kiểm tra trạng thái các Container:
```bash
docker compose ps
```
> **Kết quả mong đợi:** Tất cả 9 containers đều ở trạng thái `Up (healthy)`.

### 6.2. Chẩn đoán kết nối mạng LAN tới 4 nhóm:
```bash
curl -H "Authorization: Bearer local-dev-token" http://localhost:8000/api/v1/analytics/integration/status
```

### 6.3. Chạy toàn bộ bộ test tự động Newman:
```bash
# 1. Cài đặt các gói kiểm thử (chỉ cần chạy lần đầu)
npm install

# 2. Thực thi bộ test tự động
npm run test:compose
```
> **Kết quả mong đợi:** **44 / 44 Assertions đạt 100% PASS** trong ~5s! Báo cáo HTML được lưu tại `reports/newman-lab05-compose.html`.

---

## 7. Các lệnh quản trị hữu ích

```bash
# Xem log trực tiếp của Worker (theo dõi nhận tin nhắn MQTT)
docker compose logs -f worker

# Xem log của Analytics API & Dashboard
docker compose logs -f api

# Xem log của MQTT Broker
docker compose logs -f mqtt-broker

# Dừng toàn bộ hệ thống
docker compose down

# Dừng và xóa sạch toàn bộ dữ liệu trong Database để làm mới
docker compose down -v
```