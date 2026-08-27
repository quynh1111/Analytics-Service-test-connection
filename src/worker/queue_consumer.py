import asyncio
import json
import os
import httpx

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://api:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

# 4 Queues theo hợp đồng event-contract-template.md
QUEUES = [
    "iot.telemetry",     # Nhóm 1: IoT Ingestion (telemetry.ingested, device.status.changed)
    "camera.events",     # Nhóm 2: Camera Stream / AI Vision (camera.motion.detected, camera.frame.analyzed, camera.status.changed)
    "business.events",   # Nhóm 6: Core Business (business.alert.created, business.policy.decision.created, business.alert.resolved)
    "access.events",     # Nhóm 3: Access Gate (access.log.created, access.denied)
]

async def forward_to_analytics(payload: dict) -> bool:
    """Forward event nhận được từ Queue sang Analytics Ingestion Endpoint."""
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}
            res = await client.post(
                f"{ANALYTICS_SERVICE_URL}/api/v1/analytics/events/ingest",
                json=payload,
                headers=headers,
            )
            return res.status_code in (200, 201)
    except Exception as exc:
        print(f"[Queue Forwarder Error] Không thể forward sang Analytics API: {exc}")
        return False

async def start_queue_listener():
    """Lắng nghe 4 queues trên RabbitMQ."""
    try:
        import aio_pika
    except ImportError:
        print("[Queue Listener] aio_pika chưa được cài đặt, bỏ qua chế độ AMQP.")
        return

    while True:
        try:
            print(f"[Queue Listener] Đang kết nối tới RabbitMQ: {RABBITMQ_URL}")
            connection = await aio_pika.connect_robust(RABBITMQ_URL)
            async with connection:
                channel = await connection.channel()
                await channel.set_qos(prefetch_count=10)

                for queue_name in QUEUES:
                    queue = await channel.declare_queue(queue_name, durable=True)

                    async def make_consumer(q_name):
                        async def on_message(message: aio_pika.IncomingMessage):
                            async with message.process():
                                try:
                                    data = json.loads(message.body.decode())
                                    event_type = data.get("eventType", "unknown")
                                    event_id = data.get("eventId", "unknown")
                                    print(f"📥 [Queue: {q_name}] Nhận event '{event_type}' (ID: {event_id})")
                                    success = await forward_to_analytics(data)
                                    if success:
                                        print(f"✅ [Queue: {q_name}] Đã lưu vào TimescaleDB thành công.")
                                except Exception as err:
                                    print(f"❌ [Queue: {q_name}] Lỗi parse payload: {err}")
                        return on_message

                    handler = await make_consumer(queue_name)
                    await queue.consume(handler)
                    print(f"📡 [Queue Listener] Đã đăng ký lắng nghe trên Queue '{queue_name}'")

                print("🟢 [Queue Listener] Đang hoạt động và sẵn sàng nhận message từ các nhóm!")
                # Chờ vĩnh viễn
                await asyncio.Future()

        except asyncio.CancelledError:
            print("[Queue Listener] Đã dừng listener.")
            break
        except Exception as e:
            print(f"⚠️ [Queue Listener] Chưa kết nối được Broker ({e}). Thử lại sau 5s...")
            await asyncio.sleep(5)
