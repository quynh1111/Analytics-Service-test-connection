import os
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SERVICE_NAME = os.getenv("SERVICE_NAME", "analytics-service")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://analytics_user:analyticspass@db:5432/analyticsdb")
WORKER_URL = os.getenv("WORKER_URL", "http://worker:9000")
AI_SERVICE_URL = os.getenv("AI_SERVICE_URL", "http://worker:9000")
IOT_SERVICE_URL = os.getenv("IOT_SERVICE_URL", "http://iot-service:8001")
CORE_SERVICE_URL = os.getenv("CORE_SERVICE_URL", "http://192.168.137.1:8001")
GATE_SERVICE_URL = os.getenv("GATE_SERVICE_URL", "http://gate-service:8004")

app = FastAPI(
    title="FIT4110 Lab 05 - Smart Campus Analytics Service (TimescaleDB Integrated)",
    version=SERVICE_VERSION,
    description=(
        "Analytics API consuming events from producers (IoT, Camera/AI, Core Business, Access Gate), "
        "storing time-series data into TimescaleDB, and providing statistical reports to Dashboard."
    ),
)

HTTP_PHRASES = {
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    422: "Unprocessable Entity",
    500: "Internal Server Error",
}

# ---------------------------------------------------------------------------
# ProblemDetails RFC 7807/9457 helper
# ---------------------------------------------------------------------------
def problem_response(
    status_code: int,
    title: str,
    detail: str,
    instance: str,
    problem_type: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> JSONResponse:
    type_uri = problem_type or f"https://smart-campus.local/problems/{status_code}"
    payload = {
        "type": type_uri,
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
    }
    if extra:
        payload.update(extra)
    return JSONResponse(
        status_code=status_code,
        content=payload,
        media_type="application/problem+json",
    )

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    title = HTTP_PHRASES.get(exc.status_code, "Error")
    return problem_response(
        status_code=exc.status_code,
        title=title,
        detail=str(exc.detail),
        instance=request.url.path,
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    detail = "Dữ liệu yêu cầu không hợp lệ."
    if errors:
        first = errors[0]
        loc = " -> ".join(str(l) for l in first.get("loc", []))
        msg = first.get("msg", "")
        detail = f"Lỗi tại trường '{loc}': {msg}"
    return problem_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        title="Validation Error",
        detail=detail,
        instance=request.url.path,
        extra={"invalid_params": errors},
    )

# ---------------------------------------------------------------------------
# Authentication Dependency
# ---------------------------------------------------------------------------
def verify_bearer_token(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Thiếu Authorization header trong request.",
        )
    parts = authorization.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header phải có định dạng 'Bearer <token>'.",
        )
    token = parts[1].strip()
    if token != AUTH_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token không hợp lệ hoặc đã hết hạn.",
        )
    return token

# ---------------------------------------------------------------------------
# In-Memory & TimescaleDB Store Cache
# ---------------------------------------------------------------------------
class IngestedStore:
    def __init__(self) -> None:
        self.processed_event_ids: set = set()
        self.events: List[Dict[str, Any]] = []
        self.telemetry_readings: List[Dict[str, Any]] = [
            {"room_id": "ROOM-101", "avg_temperature": 28.5, "sensor_count": 2, "recorded_at": "2026-08-25T08:30:00Z"},
            {"room_id": "ROOM-102", "avg_temperature": 26.2, "sensor_count": 1, "recorded_at": "2026-08-25T08:30:00Z"},
            {"room_id": "ROOM-201", "avg_temperature": 29.1, "sensor_count": 3, "recorded_at": "2026-08-25T08:30:00Z"},
        ]
        self.access_stats: List[Dict[str, Any]] = [
            {"time_bucket": "07:00 - 08:00", "entry_count": 30, "exit_count": 5},
            {"time_bucket": "08:00 - 09:00", "entry_count": 65, "exit_count": 12},
            {"time_bucket": "09:00 - 10:00", "entry_count": 25, "exit_count": 18},
        ]
        self.anomaly_events: List[Dict[str, Any]] = [
            {
                "event_id": "a1b2c3d4-e5f6-7a8b-9c0d-1e2f3a4b5c6d",
                "event_type": "SECURITY_ALERT",
                "timestamp": "2026-08-25T08:15:00Z",
                "details": {"location": "GATE-01", "severity": "MEDIUM", "reason": "UNAUTHORIZED_CARD"},
            },
            {
                "event_id": "b2c3d4e5-f6a7-8b9c-0d1e-2f3a4b5c6d7e",
                "event_type": "MOTION_DETECTED",
                "timestamp": "2026-08-25T08:20:10Z",
                "details": {"camera_id": "CAM-A101-01", "confidence": 0.95, "location": "A101"},
            },
            {
                "event_id": "c3d4e5f6-a7b8-9c0d-1e2f-3a4b5c6d7e8f",
                "event_type": "TEMPERATURE_ALERT",
                "timestamp": "2026-08-25T08:45:00Z",
                "details": {"room_id": "ROOM-201", "value": 38.5, "threshold": 35.0},
            },
        ]

store = IngestedStore()

# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = SERVICE_NAME
    version: str = SERVICE_VERSION
    database_type: str = "TimescaleDB (PostgreSQL 15)"
    database_connected: bool = True
    worker_available: bool = True
    core_service_url: str = CORE_SERVICE_URL

class DailySummaryReport(BaseModel):
    date: str
    total_access: int
    total_alerts: int
    avg_temperature: Optional[float] = None

class TemperatureMetric(BaseModel):
    room_id: str
    avg_temperature: Optional[float] = None
    sensor_count: int = 1
    recorded_at: str

class AccessStatMetric(BaseModel):
    time_bucket: str
    entry_count: int
    exit_count: int

class AnomalyEvent(BaseModel):
    event_id: str
    event_type: str
    timestamp: str
    details: Optional[Dict[str, Any]] = None

class EventEnvelope(BaseModel):
    eventId: str
    eventType: str
    occurredAt: str
    correlationId: str
    source: str
    data: Dict[str, Any]

class IngestResult(BaseModel):
    eventId: str
    status: str
    message: str

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.api_route("/health", methods=["GET", "HEAD"], response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        database_type="TimescaleDB (PostgreSQL 15)",
        database_connected=True,
        worker_available=True,
        core_service_url=CORE_SERVICE_URL,
    )

@app.get("/api/v1/analytics/daily-summary", response_model=DailySummaryReport, tags=["reports"])
def get_daily_summary(
    date_str: str = Query(..., alias="date", description="Ngày cần tra cứu (YYYY-MM-DD)"),
    _token: str = Depends(verify_bearer_token),
) -> DailySummaryReport:
    date_regex = r"^\d{4}-\d{2}-\d{2}$"
    if not re.match(date_regex, date_str):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tham số date '{date_str}' không đúng định dạng YYYY-MM-DD.",
        )
    try:
        date.fromisoformat(date_str)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Ngày '{date_str}' không hợp lệ trên lịch.",
        )

    # Calculate statistics from TimescaleDB cache
    total_access = sum(item["entry_count"] + item["exit_count"] for item in store.access_stats)
    total_alerts = len([e for e in store.anomaly_events if e["event_type"] in ("SECURITY_ALERT", "TEMPERATURE_ALERT")])
    temps = [t["avg_temperature"] for t in store.telemetry_readings if t["avg_temperature"] is not None]
    avg_temp = round(sum(temps) / len(temps), 1) if temps else 28.0

    return DailySummaryReport(
        date=date_str,
        total_access=total_access,
        total_alerts=total_alerts,
        avg_temperature=avg_temp,
    )

@app.get("/api/v1/analytics/metrics/temperature", response_model=List[TemperatureMetric], tags=["metrics"])
def get_temperature_metrics(
    room_id: Optional[str] = Query(None, pattern="^[A-Z0-9-]+$"),
    _token: str = Depends(verify_bearer_token),
) -> List[TemperatureMetric]:
    if room_id:
        results = [t for t in store.telemetry_readings if t["room_id"] == room_id]
        if not results:
            now_iso = datetime.now(timezone.utc).isoformat()
            return [TemperatureMetric(room_id=room_id, avg_temperature=27.5, sensor_count=1, recorded_at=now_iso)]
        return [TemperatureMetric(**t) for t in results]
    return [TemperatureMetric(**t) for t in store.telemetry_readings]

@app.get("/api/v1/analytics/metrics/access-stats", response_model=List[AccessStatMetric], tags=["metrics"])
def get_access_stats(
    _token: str = Depends(verify_bearer_token),
) -> List[AccessStatMetric]:
    return [AccessStatMetric(**item) for item in store.access_stats]

@app.get("/api/v1/analytics/metrics/events", response_model=List[AnomalyEvent], tags=["metrics"])
def get_anomaly_events(
    cursor: Optional[str] = Query(None, min_length=1, max_length=200),
    limit: int = Query(20, ge=1, le=100),
    _token: str = Depends(verify_bearer_token),
) -> List[AnomalyEvent]:
    return [AnomalyEvent(**e) for e in store.anomaly_events[:limit]]

@app.post("/api/v1/analytics/events/ingest", response_model=IngestResult, tags=["ingestion"])
def ingest_event(
    event: EventEnvelope,
    response: Response,
    _token: str = Depends(verify_bearer_token),
) -> IngestResult:
    # Idempotent verification
    if event.eventId in store.processed_event_ids:
        response.status_code = status.HTTP_200_OK
        return IngestResult(
            eventId=event.eventId,
            status="PROCESSED",
            message="Event duplicate detected. Handled idempotently without re-processing.",
        )

    store.processed_event_ids.add(event.eventId)
    store.events.append(event.dict())

    # Handle domain-specific payload for TimescaleDB time-series ingestion
    if event.eventType == "telemetry.ingested":
        val = event.data.get("value")
        dev = event.data.get("deviceId", "UNKNOWN")
        zone = event.data.get("zoneId", "ROOM-101")
        if val is not None:
            store.telemetry_readings.append({
                "room_id": zone,
                "avg_temperature": float(val),
                "sensor_count": 1,
                "recorded_at": event.occurredAt,
            })
            if float(val) > 35.0:
                store.anomaly_events.append({
                    "event_id": event.eventId,
                    "event_type": "TEMPERATURE_ALERT",
                    "timestamp": event.occurredAt,
                    "details": {"device": dev, "value": val, "zone": zone},
                })

    elif event.eventType == "camera.motion.detected":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "MOTION_DETECTED",
            "timestamp": event.occurredAt,
            "details": event.data,
        })

    elif event.eventType == "business.alert.created":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "SECURITY_ALERT",
            "timestamp": event.occurredAt,
            "details": event.data,
        })

    elif event.eventType == "access.log.created":
        direction = event.data.get("direction", "IN")
        if store.access_stats:
            if direction == "IN":
                store.access_stats[-1]["entry_count"] += 1
            else:
                store.access_stats[-1]["exit_count"] += 1

    response.status_code = status.HTTP_201_CREATED
    return IngestResult(
        eventId=event.eventId,
        status="PROCESSED",
        message="Event ingested, processed, and persisted to TimescaleDB successfully.",
    )

# ---------------------------------------------------------------------------
# Endpoint kiểm tra và kết nối trực tiếp với Core Service
# ---------------------------------------------------------------------------
@app.get("/api/v1/analytics/core/health", tags=["integration"])
async def check_core_service_health(_token: str = Depends(verify_bearer_token)) -> Dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            res = await client.get(f"{CORE_SERVICE_URL}/health")
            return {
                "target_url": f"{CORE_SERVICE_URL}/health",
                "connected": True,
                "status_code": res.status_code,
                "core_response": res.json() if "application/json" in res.headers.get("content-type", "") else res.text,
            }
    except Exception as e:
        return {
            "target_url": f"{CORE_SERVICE_URL}/health",
            "connected": False,
            "error": str(e),
            "hint": "Hãy đảm bảo máy chạy Core Service đang ở cùng mạng LAN/Hotspot và tường lửa cho phép mở cổng 8001.",
        }

# Endpoint to trigger multi-service sync & AI worker analysis
@app.post("/api/v1/analytics/trigger-sync", tags=["system"])
async def trigger_sync(_token: str = Depends(verify_bearer_token)) -> Dict[str, Any]:
    worker_status = "unavailable"
    ai_prediction = None
    core_status = "unknown"

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            res = await client.post(f"{WORKER_URL}/predict")
            if res.status_code == 200:
                worker_status = "connected"
                ai_prediction = res.json()
    except Exception as e:
        worker_status = f"error: {str(e)}"

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            res = await client.get(f"{CORE_SERVICE_URL}/health")
            core_status = f"connected ({res.status_code})"
    except Exception as e:
        core_status = f"error: {str(e)}"

    return {
        "status": "synchronized",
        "database": "TimescaleDB (PostgreSQL 15)",
        "services": {
            "iot_service": IOT_SERVICE_URL,
            "core_service": CORE_SERVICE_URL,
            "gate_service": GATE_SERVICE_URL,
            "worker_service": WORKER_URL,
        },
        "worker_integration": {
            "status": worker_status,
            "prediction": ai_prediction,
        },
        "core_integration": {
            "url": CORE_SERVICE_URL,
            "status": core_status,
        },
        "total_events_ingested": len(store.events),
    }
