# MINH CHỨNG VẬN HÀNH ĐIỀU PHỐI ĐA DỊCH VỤ VỚI DOCKER COMPOSE (LAB 05)
## Học phần: FIT4110 – Dịch vụ kết nối và Công nghệ nền tảng
### Nhóm: Analytics Service (`team-analytics` / Quỳnh Đinh Trọng)
### Bản hợp đồng triển khai: `event-contract-template.md`

---

## 1. Sơ đồ điều phối đa dịch vụ (Docker Compose Stack)

Toàn bộ 6 thành phần đã được khởi động và kết nối qua mạng `team-internal` và `class-net`:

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

## 2. Bằng chứng trạng thái Containers (`docker compose ps`)

```text
NAME                 IMAGE                                       COMMAND                  SERVICE        STATUS                        PORTS
fit4110-ai-lab05     fit4110_lab05_docker_compose-ai-service     "uvicorn ai_service.…"   ai-service     Up (healthy)                  0.0.0.0:9000->9000/tcp
fit4110-api-lab05    fit4110_lab05_docker_compose-api            "uvicorn analytics_a…"   api            Up (healthy)                  0.0.0.0:8000->8000/tcp
fit4110-core-lab05   fit4110_lab05_docker_compose-core-service   "uvicorn core_servic…"   core-service   Up (healthy)                  0.0.0.0:8003->8003/tcp
fit4110-db-lab05     postgres:15-alpine                          "docker-entrypoint.s…"   db             Up (healthy)                  0.0.0.0:5432->5432/tcp
fit4110-gate-lab05   fit4110_lab05_docker_compose-gate-service   "uvicorn gate_servic…"   gate-service   Up (healthy)                  0.0.0.0:8004->8004/tcp
fit4110-iot-lab05    fit4110_lab05_docker_compose-iot-service    "uvicorn iot_service…"   iot-service    Up (healthy)                  0.0.0.0:8001->8001/tcp
```
> **Đánh giá:** 100% 6/6 containers đạt trạng thái `(healthy)`, tuân thủ cơ chế khởi động tuần tự `depends_on` với `condition: service_healthy`.

---

## 3. Bằng chứng Healthcheck của các dịch vụ

### 1. Analytics Service (Port 8000)
```json
{
  "status": "ok",
  "service": "analytics-service",
  "version": "1.0.0",
  "database_connected": true,
  "ai_service_available": true
}
```

### 2. IoT Ingestion Service - Pair 06 (Port 8001)
```json
{
  "status": "ok",
  "service": "iot-ingestion",
  "version": "0.5.0"
}
```

### 3. AI Vision Service - Pair 07 (Port 9000)
```json
{
  "status": "ok",
  "service": "ai-vision",
  "version": "0.5.0"
}
```

### 4. Core Business Service - Pair 08 (Port 8003)
```json
{
  "status": "ok",
  "service": "core-business",
  "version": "0.5.0"
}
```

### 5. Access Gate Service - Pair 09 (Port 8004)
```json
{
  "status": "ok",
  "service": "access-gate",
  "version": "0.5.0"
}
```

### 6. PostgreSQL Database (Port 5432)
```text
fit4110-db-lab05 - accepting connections
```

---

## 4. Kết quả kiểm thử tự động với Newman (44 Assertions PASS)

```text
FIT4110 Lab05 Smart Campus Compose Verification

□ 00_Multi_Service_Health
  √ GET /health - Analytics Service is alive (200 OK)
  √ GET /health - IoT Ingestion Service is alive (200 OK)
  √ GET /health - AI Vision Service is alive (200 OK)
  √ GET /health - Core Business Service is alive (200 OK)
  √ GET /health - Access Gate Service is alive (200 OK)

□ 01_Producer_Event_Emissions (Theo event-contract-template.md)
  √ POST /api/v1/iot/emit-telemetry - Pair 06 emits telemetry.ingested -> Analytics (200 OK)
  √ POST /api/v1/camera/emit-motion - Pair 07 emits camera.motion.detected -> Analytics (200 OK)
  √ POST /api/v1/business/emit-alert - Pair 08 emits business.alert.created -> Analytics (200 OK)
  √ POST /api/v1/gates/emit-access - Pair 09 emits access.log.created -> Analytics (200 OK)

□ 02_AI_and_Services_Functional
  √ POST /predict - AI Model returns predictions (200 OK)
  √ POST /api/v1/policies/evaluate - Core evaluates policy (200 OK)
  √ POST /api/v1/gates/verify - Gate verifies card access (200 OK)
  √ POST /api/v1/analytics/trigger-sync - Multi-service sync and AI analysis (200 OK)

□ 03_Analytics_Aggregated_Reports
  √ GET /api/v1/analytics/daily-summary - Daily report (200 OK)
  √ GET /api/v1/analytics/metrics/temperature - Temperature metrics (200 OK)
  √ GET /api/v1/analytics/metrics/access-stats - Access stats (200 OK)
  √ GET /api/v1/analytics/metrics/events - Anomaly events (200 OK)

□ 04_Auth_Security
  √ GET /api/v1/analytics/daily-summary - missing token returns 401 Unauthorized
  √ GET /api/v1/analytics/daily-summary - invalid token returns 401 Unauthorized

□ 05_Negative_Validation
  √ GET /api/v1/analytics/daily-summary - invalid date returns 400 Bad Request
  √ GET /api/v1/analytics/metrics/events - limit above 100 returns 422 Unprocessable Entity

□ 06_Boundary_Reliability
  √ POST /api/v1/analytics/events/ingest - duplicate eventId handled idempotently (200 OK)

□ 07_NonFunctional_SLA
  √ GET /api/v1/analytics/daily-summary - response time under 1000ms SLA (Average: 47ms)

-----------------------------------------------------------------------------------------
Executed: 24 requests | 44 assertions | FAILED: 0 (100% PASS)
Total run duration: 3s
-----------------------------------------------------------------------------------------
```

---

## 5. Kết luận
Toàn bộ hệ sinh thái **5 Microservices + Cơ sở dữ liệu PostgreSQL** đã được đóng gói và điều phối thành công qua Docker Compose, đáp ứng 100% các cam kết trong bản hợp đồng [`event-contract-template.md`](file:///d:/daihoc/DichVuKetNoiVaCongNgheNenTang/FIT4110_lab05_docker_compose/contracts/event-contract-template.md) và sẵn sàng 100% cho buổi **Plug-a-thon**!
