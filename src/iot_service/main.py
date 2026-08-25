import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import FastAPI, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

SERVICE_NAME = "iot-ingestion"
SERVICE_VERSION = "0.5.0"
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

app = FastAPI(
    title="Smart Campus - IoT Ingestion Service (Pair 06)",
    version=SERVICE_VERSION,
    description="IoT Ingestion Service emitting telemetry.ingested and device.status.changed events.",
)

@app.api_route("/health", methods=["GET", "HEAD"], tags=["system"])
def health() -> Dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}

class TelemetryEmitRequest(BaseModel):
    deviceId: str = "SENSOR-001"
    zoneId: str = "ZONE-A"
    metric: str = "temperature"
    value: float = 31.5
    unit: str = "celsius"

@app.post("/api/v1/iot/emit-telemetry", tags=["producer"])
async def emit_telemetry(req: TelemetryEmitRequest) -> Dict[str, Any]:
    event_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    correlation_id = str(uuid.uuid4())

    event_payload = {
        "eventId": event_id,
        "eventType": "telemetry.ingested",
        "occurredAt": now_iso,
        "correlationId": correlation_id,
        "source": SERVICE_NAME,
        "data": {
            "deviceId": req.deviceId,
            "zoneId": req.zoneId,
            "metric": req.metric,
            "value": req.value,
            "unit": req.unit,
            "sampledAt": now_iso,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            headers = {"Authorization": f"Bearer {AUTH_TOKEN}"}
            res = await client.post(
                f"{ANALYTICS_SERVICE_URL}/api/v1/analytics/events/ingest",
                json=event_payload,
                headers=headers,
            )
            return {
                "status": "emitted",
                "analytics_response_code": res.status_code,
                "event": event_payload,
            }
    except Exception as e:
        return {
            "status": "stored_locally",
            "error": str(e),
            "event": event_payload,
        }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
