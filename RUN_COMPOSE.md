# HƯỚNG DẪN CHẠY VÀ VẬN HÀNH TOÀN BỘ HỆ SINH THÁI DỊCH VỤ DOCKER COMPOSE (LAB 05)
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Nhóm: Analytics Service (`team-analytics` / Quỳnh Đinh Trọng)

Tài liệu này hướng dẫn chi tiết cách khởi động, vận hành và kiểm thử tự động toàn bộ hệ sinh thái **5 Microservices + Cơ sở dữ liệu PostgreSQL** của Smart Campus dựa trên hợp đồng [`event-contract-template.md`](file:///d:/daihoc/DichVuKetNoiVaCongNgheNenTang/FIT4110_lab05_docker_compose/contracts/event-contract-template.md).

---

## 1. Danh sách các dịch vụ trong Docker Compose Stack

| Container Name | Service | Cổng | Vai trò |
|---|---|:---:|---|
| **`fit4110-api-lab05`** | **Analytics Service** | `8000` | Consumer trung tâm, lưu DB, cung cấp API Dashboard (`/daily-summary`, `/metrics/...`). |
| **`fit4110-iot-lab05`** | **IoT Ingestion (Pair 06)** | `8001` | Đo cảm biến, phát sinh `telemetry.ingested` và `device.status.changed`. |
| **`fit4110-ai-lab05`** | **AI Vision (Pair 07)** | `9000` | Phân tích ảnh `/predict`, `/detect`, phát sinh `camera.motion.detected`. |
| **`fit4110-core-lab05`** | **Core Business (Pair 08)** | `8003` | Đánh giá policy `/policies/evaluate`, phát sinh `business.alert.created`. |
| **`fit4110-gate-lab05`** | **Access Gate (Pair 09)** | `8004` | Xác thực thẻ `/gates/verify`, phát sinh `access.log.created`, `access.denied`. |
| **`fit4110-db-lab05`** | **PostgreSQL Database** | `5432` | Lưu trữ dữ liệu chuỗi thời gian bền vững với Named Volume `db-data`. |

---

## 2. Các bước chạy nhanh (3 bước)

### Bước 1: Chuẩn bị file cấu hình môi trường
```bash
cp .env.example .env
```

### Bước 2: Khởi động toàn bộ stack với Docker Compose
```bash
docker compose up -d --build
```
> **Giải thích:** Docker Compose sẽ build image, khởi tạo mạng nội bộ `team-internal` và mạng kết nối `class-net`, khởi động DB và AI service trước (`condition: service_healthy`), sau đó khởi động Analytics Service và các Producer services.

### Bước 3: Kiểm tra trạng thái các container
```bash
docker compose ps
```
> **Kết quả mong đợi:** Tất cả 6 containers đều ở trạng thái `Up (healthy)`.

---

## 3. Kiểm tra Healthcheck từng service

```bash
# 1. Analytics Service
curl http://localhost:8000/health

# 2. IoT Ingestion Service (Pair 06)
curl http://localhost:8001/health

# 3. AI Vision Service (Pair 07)
curl http://localhost:9000/health

# 4. Core Business Service (Pair 08)
curl http://localhost:8003/health

# 5. Access Gate Service (Pair 09)
curl http://localhost:8004/health

# 6. Database PostgreSQL
docker exec fit4110-db-lab05 pg_isready -U analytics_user
```

---

## 4. Chạy kiểm thử tự động toàn diện với Newman

Chạy bộ test suite kiểm tra toàn bộ luồng tích hợp giữa 5 service:
```bash
npm run test:compose
```
> Báo cáo HTML và XML sẽ được xuất vào thư mục `reports/`:
> - `reports/newman-lab05-compose.html`
> - `reports/newman-lab05-compose.xml`

---

## 5. Dừng hệ thống khi không sử dụng
```bash
docker compose down
```
> Để xóa sạch cả dữ liệu database trong volume:
> ```bash
> docker compose down -v
> ```