import json
import os
import ssl
import sys
import threading
import time
import httpx
import paho.mqtt.client as mqtt

# ---------------------------------------------------------------------------
# MQTT Configuration (Local & Class-wide MQTT Broker)
# ---------------------------------------------------------------------------
MQTT_BROKER_HOST = os.getenv("MQTT_BROKER_HOST", "mqtt-broker")
MQTT_BROKER_PORT = int(os.getenv("MQTT_BROKER_PORT", "1883"))
MQTT_USERNAME = os.getenv("MQTT_USERNAME", "")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://api:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

# Danh sách toàn bộ các Topics theo chuẩn event-contract-template.md
MQTT_TOPICS = [
    ("iot.telemetry", 1),       # Nhóm 1: Telemetry & Device status
    ("camera.events", 1),       # Nhóm 2: Motion, Frame analyzed, Camera status
    ("business.events", 1),     # Nhóm 6: Alerts, Policy decisions, Alert resolved
    ("access.events", 1),       # Nhóm 3: Access logs, Access denied, Swipe
    ("smart-campus/#", 1),      # Topic phân cấp theo chuẩn lớp
]

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"\n🟢 [MQTT Broker Connected] ĐÃ KẾT NỐI THÀNH CÔNG TỚI MQTT BROKER ({MQTT_BROKER_HOST}:{MQTT_BROKER_PORT})!")
        for topic, qos in MQTT_TOPICS:
            client.subscribe(topic, qos=qos)
            print(f"   📡 Đã subscribe Topic: '{topic}' (QoS {qos})")
        print("🟢 [MQTT Broker] Sẵn sàng nhận dữ liệu từ các nhóm 1, 2, 3, 6 theo đúng hợp đồng!\n")
    else:
        print(f"❌ [MQTT Broker Error] Lỗi kết nối MQTT, mã lỗi: {rc}")

def on_message(client, userdata, msg):
    try:
        topic = msg.topic
        raw_body = msg.payload.decode("utf-8")
        print(f"\n📩 [MQTT Received] Nhận message từ Topic '{topic}':")
        print(f"   Payload: {raw_body}")

        data = json.loads(raw_body)

        # Trích xuất hoặc sinh các trường bắt buộc theo chuẩn EventEnvelope
        event_id = data.get("eventId") or data.get("event_id") or f"mqtt-{int(time.time()*1000)}"
        event_type = data.get("eventType") or data.get("event_type")

        # Tự động suy diễn eventType theo topic nếu payload gửi dạng thô
        if not event_type:
            if "iot" in topic or "telemetry" in topic:
                event_type = "telemetry.ingested"
            elif "camera" in topic or "motion" in topic:
                event_type = "camera.motion.detected"
            elif "business" in topic or "alert" in topic:
                event_type = "business.alert.created"
            elif "access" in topic or "gate" in topic:
                event_type = "access.log.created"
            else:
                event_type = "generic.event"

        source = data.get("source") or data.get("source_service")
        if not source:
            if "iot" in topic: source = "iot-ingestion"
            elif "camera" in topic: source = "camera-stream"
            elif "business" in topic: source = "core-business"
            elif "access" in topic: source = "access-gate"
            else: source = "mqtt-producer"

        occurred_at = data.get("occurredAt") or data.get("occurred_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        correlation_id = data.get("correlationId") or data.get("correlation_id") or f"corr-{int(time.time()*1000)}"

        # Nếu data nằm trong trường 'data' thì giữ nguyên, nếu là flat JSON thì bọc lại
        inner_data = data.get("data") if "data" in data and isinstance(data["data"], dict) else data

        normalized_envelope = {
            "eventId": str(event_id),
            "eventType": str(event_type),
            "occurredAt": occurred_at,
            "correlationId": str(correlation_id),
            "source": str(source),
            "data": inner_data,
        }

        # Gửi sang Analytics API để lưu TimescaleDB và cập nhật Live Dashboard
        headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}
        res = httpx.post(
            f"{ANALYTICS_SERVICE_URL}/api/v1/analytics/events/ingest",
            json=normalized_envelope,
            headers=headers,
            timeout=5.0,
        )
        print(f"✅ [MQTT Ingestion Success] Event '{event_type}' đã lưu TimescaleDB (HTTP {res.status_code})")

    except Exception as exc:
        print(f"❌ [MQTT Ingestion Error] Lỗi xử lý message: {exc}")

def start_mqtt_subscriber():
    """Khởi động MQTT Subscriber client kết nối tới MQTT Broker."""
    while True:
        try:
            client = mqtt.Client(client_id=f"analytics-service-worker-{int(time.time())}", protocol=mqtt.MQTTv311)
            if MQTT_USERNAME and MQTT_PASSWORD:
                client.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)

            client.on_connect = on_connect
            client.on_message = on_message

            print(f"🚀 [MQTT Subscriber] Đang kết nối tới MQTT Broker: {MQTT_BROKER_HOST}:{MQTT_BROKER_PORT}...")
            client.connect(MQTT_BROKER_HOST, MQTT_BROKER_PORT, 60)
            client.loop_forever()

        except Exception as err:
            print(f"⚠️ [MQTT Subscriber] Chưa kết nối được Broker ({err}). Thử lại sau 5s...")
            time.sleep(5)

def launch_mqtt_thread():
    t = threading.Thread(target=start_mqtt_subscriber, daemon=True)
    t.start()
