import json
import time
import uuid
import paho.mqtt.client as mqtt

BROKER = "127.0.0.1"
PORT = 1883

client = mqtt.Client(client_id="test-publisher", protocol=mqtt.MQTTv311)
client.connect(BROKER, PORT, 60)

events = [
    # 1. Nhóm 1 - IoT Telemetry (telemetry.ingested)
    (
        "iot.telemetry",
        {
            "eventId": str(uuid.uuid4()),
            "eventType": "telemetry.ingested",
            "occurredAt": "2026-08-27T08:35:00Z",
            "correlationId": str(uuid.uuid4()),
            "source": "iot-ingestion",
            "data": {
                "deviceId": "SENSOR-MQTT-01",
                "zoneId": "ROOM-101",
                "metric": "temperature",
                "value": 32.4,
                "unit": "celsius",
                "sampledAt": "2026-08-27T08:34:58Z"
            }
        }
    ),
    # 2. Nhóm 2 - Camera Stream (camera.motion.detected)
    (
        "camera.events",
        {
            "eventId": str(uuid.uuid4()),
            "eventType": "camera.motion.detected",
            "occurredAt": "2026-08-27T08:35:10Z",
            "correlationId": str(uuid.uuid4()),
            "source": "camera-stream",
            "data": {
                "cameraId": "CAM-A101-01",
                "locationId": "A101",
                "detectionId": "DET-MQTT-01",
                "confidence": 0.98,
                "detectedAt": "2026-08-27T08:35:10Z"
            }
        }
    ),
    # 3. Nhóm 6 - Core Business (business.alert.created)
    (
        "business.events",
        {
            "eventId": str(uuid.uuid4()),
            "eventType": "business.alert.created",
            "occurredAt": "2026-08-27T08:35:20Z",
            "correlationId": str(uuid.uuid4()),
            "source": "core-business",
            "data": {
                "alert_id": "ALT-MQTT-01",
                "alert_type": "CAPACITY_LIMIT",
                "location": "BUILDING-A",
                "severity": "HIGH",
                "created_at": "2026-08-27T08:35:20Z"
            }
        }
    ),
    # 4. Nhóm 3 - Access Gate (access.log.created)
    (
        "access.events",
        {
            "eventId": str(uuid.uuid4()),
            "eventType": "access.log.created",
            "occurredAt": "2026-08-27T08:35:30Z",
            "correlationId": str(uuid.uuid4()),
            "source": "access-gate",
            "data": {
                "gate_id": "GATE-01",
                "direction": "IN",
                "card_id_hash": "sha256:mqtt_student_123",
                "user_type": "student",
                "recorded_at": "2026-08-27T08:35:30Z"
            }
        }
    ),
]

for topic, payload in events:
    msg = json.dumps(payload)
    client.publish(topic, msg, qos=1)
    print(f"✅ Đã bắn MQTT Event '{payload['eventType']}' lên Topic '{topic}'")
    time.sleep(0.5)

print("\n🎉 Hoàn thành bắn thử nghiệm 4 events qua MQTT Broker!")
client.disconnect()
