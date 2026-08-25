# Readiness Checklist – Lab 05 (Smart Campus Multi-Service Stack)

Đây là danh sách kiểm tra (checklist) 6 tiêu chí readiness để đảm bảo toàn bộ stack Docker Compose đa dịch vụ của **Analytics Service** đã sẵn sàng 100%:

- [x] **1. Database ready:** Container DB (`fit4110-db-lab05`) đã chạy và phản hồi `pg_isready`. Kiểm tra bằng `docker exec fit4110-db-lab05 pg_isready -U analytics_user`.
- [x] **2. AI service ready:** Container AI service (`fit4110-ai-lab05`) trả về `200` cho endpoint `/health`, cung cấp `/predict` và `/detect` hoạt động tốt.
- [x] **3. Multi-service API ready:** Container API (`fit4110-api-lab05`) cùng các Producer (`iot-service`, `core-service`, `gate-service`) đều trả về `200 OK` cho `/health`, tiếp nhận và xử lý đầy đủ các event theo `event-contract-template.md`.
- [x] **4. Environment variables:** File `.env` và `.env.example` đã được thiết lập đầy đủ cấu hình kết nối đa dịch vụ (`ANALYTICS_SERVICE_URL`, `AI_SERVICE_URL`, `DATABASE_URL`, `AUTH_TOKEN`,...). Không chứa secret thật.
- [x] **5. Network & Ports:** Mạng `team-internal` kết nối nội bộ giữa các service thông qua hostname; mạng `class-net` sẵn sàng cho Plug-a-thon; các ports `8000` (Analytics), `8001` (IoT), `8003` (Core), `8004` (Gate), `9000` (AI) và `5432` (DB) được map chính xác.
- [x] **6. Image tags & Newman Verification:** Stack được build từ Dockerfile non-root, chạy Newman test suite pass 100% các nhóm test (Health, Event Emission, Reports, Auth, Negative, Boundary, SLA) và xuất báo cáo vào `reports/`.

---

### Ghi chú cấu hình và kết quả vận hành:
- Đã đồng bộ đầy đủ **5 Microservices** theo đúng hợp đồng `event-contract-template.md` (Pair 06: IoT Ingestion, Pair 07: Camera & AI Vision, Pair 08: Core Business, Pair 09: Access Gate, và Product A: Analytics Service).
- Tất cả các container đều được trang bị Healthcheck tự động và khởi động tuần tự theo cơ chế `depends_on` với `condition: service_healthy`.