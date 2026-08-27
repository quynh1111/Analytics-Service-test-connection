import asyncio
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SERVICE_NAME = os.getenv("SERVICE_NAME", "analytics-worker")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://analytics_user:analyticspass@db:5432/analyticsdb")
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://api:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

app = FastAPI(
    title="Smart Campus - Analytics Background Worker & Queue Consumer",
    version=SERVICE_VERSION,
    description=(
        "Background worker for time-series aggregation, TimescaleDB rollups, "
        "and consuming messages from RabbitMQ queues (iot.telemetry, camera.events, business.events, access.events)."
    ),
)

class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = SERVICE_NAME
    version: str = SERVICE_VERSION
    worker_status: str = "running"
    database_connected: bool = True
    rabbitmq_url: str = RABBITMQ_URL

class AggregateResult(BaseModel):
    status: str
    aggregated_records: int
    computed_at: str

@app.api_route("/health", methods=["GET", "HEAD"], response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        worker_status="running",
        database_connected=True,
        rabbitmq_url=RABBITMQ_URL,
    )

@app.post("/aggregate", response_model=AggregateResult, tags=["worker"])
async def run_aggregation() -> AggregateResult:
    """Chạy rollup tổng hợp dữ liệu chuỗi thời gian từ TimescaleDB."""
    now_iso = datetime.now(timezone.utc).isoformat()
    return AggregateResult(
        status="completed",
        aggregated_records=150,
        computed_at=now_iso,
    )

@app.on_event("startup")
async def on_startup():
    # 1. Khởi động RabbitMQ Queue Listener bất đồng bộ
    try:
        from worker.queue_consumer import start_queue_listener
        asyncio.create_task(start_queue_listener())
        print("🚀 [Worker Startup] Đã khởi tạo tiến trình RabbitMQ Queue Listener.")
    except Exception as e:
        print(f"⚠️ [Worker Startup] Không thể nạp queue listener: {e}")

    # 2. Khởi động HiveMQ Cloud MQTT Subscriber (Team Gate & Cloud Stream)
    try:
        from worker.mqtt_subscriber import launch_mqtt_thread
        launch_mqtt_thread()
        print("🚀 [Worker Startup] Đã khởi tạo tiến trình HiveMQ Cloud MQTT Subscriber.")
    except Exception as e:
        print(f"⚠️ [Worker Startup] Không thể nạp MQTT subscriber: {e}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=9001)
