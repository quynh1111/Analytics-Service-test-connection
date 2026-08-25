import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

SERVICE_NAME = "ai-vision"
SERVICE_VERSION = "0.5.0"
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

app = FastAPI(
    title="Smart Campus - AI Vision & Camera Stream Service (Pair 07)",
    version=SERVICE_VERSION,
    description="AI Vision Service providing object detection and emitting camera events.",
)

class Prediction(BaseModel):
    objects: List[str]
    confidence: List[float]

class DetectionRequest(BaseModel):
    camera_id: str = "CAM-A101-01"
    image_url: Optional[str] = "https://example.com/frame.jpg"

class DetectionResponse(BaseModel):
    detection_id: str
    camera_id: str
    label: str
    confidence: float
    risk_level: str

@app.api_route("/health", methods=["GET", "HEAD"], tags=["system"])
def health() -> Dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}

@app.post("/predict", response_model=Prediction, tags=["ai"])
def predict() -> Prediction:
    return Prediction(objects=["person", "vehicle"], confidence=[0.95, 0.88])

@app.post("/detect", response_model=DetectionResponse, tags=["ai"])
def detect(req: DetectionRequest) -> DetectionResponse:
    return DetectionResponse(
        detection_id=f"DET-{uuid.uuid4().hex[:6].upper()}",
        camera_id=req.camera_id,
        label="person",
        confidence=0.94,
        risk_level="medium",
    )

@app.post("/api/v1/camera/emit-motion", tags=["producer"])
async def emit_motion(camera_id: str = "CAM-A101-01", location_id: str = "A101") -> Dict[str, Any]:
    event_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    correlation_id = str(uuid.uuid4())

    event_payload = {
        "eventId": event_id,
        "eventType": "camera.motion.detected",
        "occurredAt": now_iso,
        "correlationId": correlation_id,
        "source": "camera-stream",
        "data": {
            "cameraId": camera_id,
            "locationId": location_id,
            "detectionId": f"DET-{uuid.uuid4().hex[:4].upper()}",
            "confidence": 0.96,
            "detectedAt": now_iso,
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
    uvicorn.run(app, host="0.0.0.0", port=9000)