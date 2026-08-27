import json
import os
import ssl
import sys
import time
import paho.mqtt.client as mqtt

HIVEMQ_HOST = "f6f78e87db4a4c189dd3d706745a5e93.s1.eu.hivemq.cloud"
HIVEMQ_PORT = 8883
HIVEMQ_USER = "DVKN2026"
HIVEMQ_PASS = sys.argv[1] if len(sys.argv) > 1 else os.getenv("HIVEMQ_PASS", "")
TOPIC = "smart-campus/events/access"

def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"🟢 [MQTT Test] ĐÃ KẾT NỐI THÀNH CÔNG TỚI HIVEMQ CLOUD!")
        print(f"📡 [MQTT Test] Đang lắng nghe topic: '{TOPIC}'...")
        client.subscribe(TOPIC)
        client.subscribe("smart-campus/events/#")
    elif rc == 5:
        print("❌ [MQTT Test] Lỗi 5: Sai Password hoặc Username! Vui lòng kiểm tra lại mật khẩu thầy cấp.")
    else:
        print(f"❌ [MQTT Test] Lỗi kết nối, mã lỗi rc = {rc}")

def on_message(client, userdata, msg):
    print("\n" + "="*50)
    print(f"🎉 [NHẬN EVENT THẬT TỪ TEAM-GATE] Topic: {msg.topic}")
    print(f"Payload:\n{msg.payload.decode('utf-8')}")
    print("="*50)

if not HIVEMQ_PASS:
    print("Vui lòng truyền password: python scripts/test_mqtt_gate.py <mat_khau_thay_cap>")
    sys.exit(1)

client = mqtt.Client(client_id=f"test-sub-{int(time.time())}", protocol=mqtt.MQTTv311)
client.username_pw_set(HIVEMQ_USER, HIVEMQ_PASS)
client.tls_set(cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS)
client.on_connect = on_connect
client.on_message = on_message

print(f"Đang thử kết nối tới {HIVEMQ_HOST}:{HIVEMQ_PORT} với User: {HIVEMQ_USER}...")
client.connect(HIVEMQ_HOST, HIVEMQ_PORT, 60)
client.loop_forever()
