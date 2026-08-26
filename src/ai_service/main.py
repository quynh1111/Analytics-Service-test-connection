import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SERVICE_NAME = os.getenv("SERVICE_NAME", "ai-vision")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "0.5.0")
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

app = FastAPI(
    title="Smart Campus - AI Vision & Camera Stream Service (Pair 07)",
    version=SERVICE_VERSION,
    description=(
        "AI Vision & Camera Stream Service providing object detection, predictions, "
        "and emitting camera events (motion, frame analysis, status changes) to Analytics Service."
    ),
)

# ---------------------------------------------------------------------------
# Problem Details RFC 7807/9457 Error Handling
# ---------------------------------------------------------------------------
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    detail = "Dữ liệu yêu cầu không hợp lệ."
    if errors:
        first = errors[0]
        loc = " -> ".join(str(l) for l in first.get("loc", []))
        msg = first.get("msg", "")
        detail = f"Lỗi tại trường '{loc}': {msg}"
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "type": "https://smart-campus.local/problems/validation-error",
            "title": "Validation Error",
            "status": 422,
            "detail": detail,
            "instance": request.url.path,
        },
        media_type="application/problem+json",
    )

# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = SERVICE_NAME
    version: str = SERVICE_VERSION

class Prediction(BaseModel):
    objects: List[str]
    confidence: List[float]

class DetectionRequest(BaseModel):
    camera_id: str = Field(default="CAM-A101-01", min_length=3, description="Mã camera")
    image_url: Optional[str] = Field(default="https://example.com/frame.jpg", description="URL ảnh")
    image_base64: Optional[str] = Field(default=None, description="Chuỗi Base64 ảnh")

class DetectionResponse(BaseModel):
    detection_id: str
    camera_id: str
    label: str
    confidence: float
    risk_level: str

class MotionEmitRequest(BaseModel):
    camera_id: str = Field(default="CAM-A101-01")
    location_id: str = Field(default="A101")
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.api_route("/health", methods=["GET", "HEAD"], response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service=SERVICE_NAME, version=SERVICE_VERSION)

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

# ---------------------------------------------------------------------------
# Producer Event Emitter (Pair 07 -> Analytics Service)
# ---------------------------------------------------------------------------
@app.post("/api/v1/camera/emit-motion", tags=["producer"])
async def emit_motion(
    camera_id: Optional[str] = Query(None),
    location_id: Optional[str] = Query(None),
    body: Optional[MotionEmitRequest] = None,
) -> Dict[str, Any]:
    cam_id = (body.camera_id if body else None) or camera_id or "CAM-A101-01"
    loc_id = (body.location_id if body else None) or location_id or "A101"
    conf = (body.confidence if body else 0.95)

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
            "cameraId": cam_id,
            "locationId": loc_id,
            "detectionId": f"DET-{uuid.uuid4().hex[:4].upper()}",
            "confidence": conf,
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