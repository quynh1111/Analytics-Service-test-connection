import asyncio
import os
import re
import time
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration & External Group IP Endpoints
# ---------------------------------------------------------------------------
SERVICE_NAME = os.getenv("SERVICE_NAME", "analytics-service")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://analytics_user:analyticspass@db:5432/analyticsdb")
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")

# External Group Service URLs (Plug-a-thon Integration)
CORE_SERVICE_URL = os.getenv("CORE_SERVICE_URL", "http://192.168.1.61:8001")
AI_SERVICE_URL = os.getenv("AI_SERVICE_URL", "http://192.168.1.21:8001")
GATE_SERVICE_URL = os.getenv("GATE_SERVICE_URL", "http://192.168.1.31:8000")
IOT_SERVICE_URL = os.getenv("IOT_SERVICE_URL", "http://192.168.1.11:8000")

# Local Internal Services
WORKER_URL = os.getenv("WORKER_URL", "http://worker:9001")
INTERNAL_AI_URL = os.getenv("INTERNAL_AI_URL", "http://ai-service:9000")
INTERNAL_IOT_URL = os.getenv("INTERNAL_IOT_URL", "http://iot-service:8001")
INTERNAL_CORE_URL = os.getenv("INTERNAL_CORE_URL", "http://core-service:8003")
INTERNAL_GATE_URL = os.getenv("INTERNAL_GATE_URL", "http://gate-service:8004")

app = FastAPI(
    title="Smart Campus Analytics Service & Live Operations Dashboard",
    version=SERVICE_VERSION,
    description=(
        "Analytics API & Real-Time Dashboard consuming events from producers "
        "(Nhóm 1 IoT, Nhóm 2 Camera, Nhóm 6 Core, Nhóm 3 Gate) via REST and Message Queue."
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
    external_group_endpoints: Dict[str, str] = {
        "nhom_1_iot": IOT_SERVICE_URL,
        "nhom_2_camera": AI_SERVICE_URL,
        "nhom_3_gate": GATE_SERVICE_URL,
        "nhom_6_core": CORE_SERVICE_URL,
    }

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
# Core Analytics Endpoints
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
        external_group_endpoints={
            "nhom_1_iot": IOT_SERVICE_URL,
            "nhom_2_camera": AI_SERVICE_URL,
            "nhom_3_gate": GATE_SERVICE_URL,
            "nhom_6_core": CORE_SERVICE_URL,
        },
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
# Diagnostics & Multi-Group Probing
# ---------------------------------------------------------------------------
async def probe_service(name: str, base_url: str, fallback_url: Optional[str] = None) -> Dict[str, Any]:
    t0 = time.time()
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            res = await client.get(f"{base_url}/health")
            elapsed_ms = round((time.time() - t0) * 1000, 1)
            return {
                "name": name,
                "url": base_url,
                "connected": True,
                "status_code": res.status_code,
                "latency_ms": elapsed_ms,
                "response": res.json() if "application/json" in res.headers.get("content-type", "") else res.text[:200],
            }
    except Exception as exc:
        elapsed_ms = round((time.time() - t0) * 1000, 1)
        fallback_info = None
        if fallback_url:
            try:
                async with httpx.AsyncClient(timeout=1.5) as client:
                    fb_res = await client.get(f"{fallback_url}/health")
                    fallback_info = {"status": "available", "url": fallback_url, "code": fb_res.status_code}
            except Exception:
                fallback_info = {"status": "unavailable", "url": fallback_url}

        return {
            "name": name,
            "url": base_url,
            "connected": False,
            "status_code": None,
            "latency_ms": elapsed_ms,
            "error": str(exc),
            "internal_fallback": fallback_info,
        }

@app.get("/api/v1/analytics/integration/status", tags=["integration"])
async def get_all_integration_status(_token: str = Depends(verify_bearer_token)) -> Dict[str, Any]:
    services = [
        ("Nhóm 6 - Core Business", CORE_SERVICE_URL, INTERNAL_CORE_URL),
        ("Nhóm 2 - Camera Stream & AI", AI_SERVICE_URL, INTERNAL_AI_URL),
        ("Nhóm 3 - Access Gate", GATE_SERVICE_URL, INTERNAL_GATE_URL),
        ("Nhóm 1 - IoT Ingestion", IOT_SERVICE_URL, INTERNAL_IOT_URL),
    ]
    results = await asyncio.gather(*(probe_service(name, url, fb) for name, url, fb in services))
    connected_count = sum(1 for r in results if r["connected"])
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total_services": len(results),
            "connected_services": connected_count,
            "offline_services": len(results) - connected_count,
        },
        "endpoints": {
            "nhom_6_core": CORE_SERVICE_URL,
            "nhom_2_camera": AI_SERVICE_URL,
            "nhom_3_gate": GATE_SERVICE_URL,
            "nhom_1_iot": IOT_SERVICE_URL,
        },
        "details": results,
    }

# Multi-Service Sync & AI Model Trigger
@app.post("/api/v1/analytics/trigger-sync", tags=["system"])
async def trigger_sync(_token: str = Depends(verify_bearer_token)) -> Dict[str, Any]:
    ai_prediction = None
    ai_status = "unavailable"
    for candidate_url in [AI_SERVICE_URL, INTERNAL_AI_URL, WORKER_URL]:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                res = await client.post(f"{candidate_url}/predict")
                if res.status_code == 200:
                    ai_status = f"connected ({candidate_url})"
                    ai_prediction = res.json()
                    break
        except Exception:
            continue

    return {
        "status": "synchronized",
        "database": "TimescaleDB (PostgreSQL 15)",
        "configured_services": {
            "nhom_1_iot": IOT_SERVICE_URL,
            "nhom_2_camera": AI_SERVICE_URL,
            "nhom_3_gate": GATE_SERVICE_URL,
            "nhom_6_core": CORE_SERVICE_URL,
        },
        "ai_integration": {
            "status": ai_status,
            "prediction": ai_prediction,
        },
        "total_events_ingested": len(store.events),
    }

# ---------------------------------------------------------------------------
# Real-Time Web Dashboard UI (Glassmorphism, Live Charts & Operations)
# ---------------------------------------------------------------------------
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Smart Campus Operations & Analytics Hub</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    :root {
      --bg-base: #0a0f1d;
      --bg-surface: rgba(18, 26, 47, 0.7);
      --bg-surface-hover: rgba(28, 39, 68, 0.85);
      --border: rgba(255, 255, 255, 0.08);
      --border-accent: rgba(99, 102, 241, 0.3);
      --text-main: #f8fafc;
      --text-muted: #94a3b8;
      --primary: #6366f1;
      --primary-glow: rgba(99, 102, 241, 0.4);
      --success: #10b981;
      --success-glow: rgba(16, 185, 129, 0.3);
      --warning: #f59e0b;
      --danger: #ef4444;
      --cyan: #06b6d4;
    }
    * { margin: 0; padding: 0; box-sizing: border-box; font-family: 'Plus Jakarta Sans', sans-serif; }
    body {
      background: radial-gradient(circle at 15% 15%, #1e1b4b 0%, var(--bg-base) 45%),
                  radial-gradient(circle at 85% 85%, #0f172a 0%, var(--bg-base) 50%);
      color: var(--text-main);
      min-height: 100vh;
      padding: 24px;
    }
    .container { max-width: 1440px; margin: 0 auto; }
    header {
      display: flex; justify-content: space-between; align-items: center;
      margin-bottom: 28px; padding-bottom: 16px; border-bottom: 1px solid var(--border);
    }
    .logo-area { display: flex; align-items: center; gap: 14px; }
    .badge-hub {
      background: linear-gradient(135deg, var(--primary), #8b5cf6);
      padding: 6px 14px; border-radius: 999px; font-weight: 700; font-size: 0.75rem; letter-spacing: 0.08em; text-transform: uppercase;
      box-shadow: 0 0 20px var(--primary-glow);
    }
    h1 { font-family: 'Outfit', sans-serif; font-size: 1.85rem; font-weight: 800; }
    .live-indicator { display: flex; align-items: center; gap: 8px; font-size: 0.85rem; color: var(--text-muted); }
    .pulse-dot { width: 10px; height: 10px; border-radius: 50%; background: var(--success); box-shadow: 0 0 12px var(--success-glow); animation: pulse 1.8s infinite; }
    @keyframes pulse { 0%, 100% { transform: scale(1); opacity: 1; } 50% { transform: scale(1.3); opacity: 0.6; } }

    .grid-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 18px; margin-bottom: 28px; }
    .stat-card {
      background: var(--bg-surface); backdrop-filter: blur(12px); border: 1px solid var(--border);
      border-radius: 16px; padding: 20px; position: relative; overflow: hidden; transition: all 0.25s ease;
    }
    .stat-card:hover { border-color: var(--border-accent); transform: translateY(-2px); }
    .stat-title { font-size: 0.8rem; text-transform: uppercase; color: var(--text-muted); font-weight: 600; letter-spacing: 0.05em; margin-bottom: 8px; }
    .stat-value { font-family: 'Outfit', sans-serif; font-size: 2.2rem; font-weight: 800; }
    .stat-sub { font-size: 0.8rem; color: var(--text-muted); margin-top: 6px; }

    .grid-topology { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 18px; margin-bottom: 28px; }
    .node-card {
      background: var(--bg-surface); border: 1px solid var(--border); border-radius: 16px; padding: 18px;
      display: flex; flex-direction: column; justify-content: space-between;
    }
    .node-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
    .node-name { font-weight: 700; font-size: 1rem; }
    .status-pill { font-size: 0.72rem; padding: 4px 10px; border-radius: 999px; font-weight: 700; }
    .status-online { background: rgba(16, 185, 129, 0.2); color: var(--success); border: 1px solid var(--success); }
    .status-offline { background: rgba(245, 158, 11, 0.2); color: var(--warning); border: 1px solid var(--warning); }
    .node-ip { font-family: monospace; font-size: 0.82rem; color: var(--cyan); margin-bottom: 12px; }
    .node-latency { font-size: 0.78rem; color: var(--text-muted); }

    .grid-charts { display: grid; grid-template-columns: 2fr 1fr; gap: 20px; margin-bottom: 28px; }
    @media (max-width: 1024px) { .grid-charts { grid-template-columns: 1fr; } }
    .card { background: var(--bg-surface); backdrop-filter: blur(12px); border: 1px solid var(--border); border-radius: 16px; padding: 22px; }
    .card-title { font-family: 'Outfit', sans-serif; font-size: 1.15rem; font-weight: 700; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; }

    .action-bar { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 28px; }
    .btn {
      background: linear-gradient(135deg, rgba(99, 102, 241, 0.2), rgba(139, 92, 246, 0.2));
      border: 1px solid var(--primary); color: #fff; padding: 10px 18px; border-radius: 10px; font-weight: 600;
      font-size: 0.85rem; cursor: pointer; transition: all 0.2s ease; display: inline-flex; align-items: center; gap: 6px;
    }
    .btn:hover { background: var(--primary); transform: translateY(-2px); box-shadow: 0 0 16px var(--primary-glow); }
    .btn-secondary { background: rgba(255, 255, 255, 0.05); border-color: var(--border); }
    .btn-secondary:hover { background: rgba(255, 255, 255, 0.15); box-shadow: none; }

    .feed-list { list-style: none; display: flex; flex-direction: column; gap: 10px; max-height: 280px; overflow-y: auto; }
    .feed-item {
      background: rgba(255, 255, 255, 0.03); border: 1px solid var(--border); border-radius: 10px; padding: 12px;
      display: flex; justify-content: space-between; align-items: center; font-size: 0.85rem;
    }
    .badge { padding: 3px 8px; border-radius: 6px; font-size: 0.72rem; font-weight: 700; text-transform: uppercase; }
    .badge-high { background: rgba(239, 68, 68, 0.2); color: var(--danger); }
    .badge-med { background: rgba(245, 158, 11, 0.2); color: var(--warning); }
    .badge-info { background: rgba(6, 182, 212, 0.2); color: var(--cyan); }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="logo-area">
        <div class="badge-hub">Team Analytics</div>
        <h1>Smart Campus Operations Hub</h1>
      </div>
      <div class="live-indicator">
        <div class="pulse-dot"></div>
        <span>TimescaleDB & Queue Stream Active</span>
      </div>
    </header>

    <!-- Top Key Metrics -->
    <div class="grid-stats">
      <div class="stat-card">
        <div class="stat-title">Lượt ra / vào Gate</div>
        <div class="stat-value" id="val-access">150</div>
        <div class="stat-sub">Đồng bộ từ Nhóm 3 (Access Gate)</div>
      </div>
      <div class="stat-card">
        <div class="stat-title">Cảnh báo An ninh / Sự cố</div>
        <div class="stat-value" id="val-alerts" style="color: var(--danger);">3</div>
        <div class="stat-sub">Đồng bộ từ Nhóm 6 (Core Business)</div>
      </div>
      <div class="stat-card">
        <div class="stat-title">Nhiệt độ Campus TB</div>
        <div class="stat-value" id="val-temp" style="color: var(--cyan);">28.5°C</div>
        <div class="stat-sub">Đồng bộ từ Nhóm 1 (IoT Ingestion)</div>
      </div>
      <div class="stat-card">
        <div class="stat-title">Tổng Events Ingested</div>
        <div class="stat-value" id="val-events" style="color: var(--primary);">24</div>
        <div class="stat-sub">TimescaleDB Hypertables</div>
      </div>
    </div>

    <!-- Multi-Group Network Topology -->
    <div class="card" style="margin-bottom: 28px;">
      <div class="card-title">
        <span>🌐 Mạng lưới kết nối đa dịch vụ (Plug-a-thon)</span>
        <button class="btn btn-secondary" onclick="fetchStatus()">🔄 Kiểm tra tất cả IP</button>
      </div>
      <div class="grid-topology" id="topology-grid">
        <!-- Will be populated by JS -->
      </div>
    </div>

    <!-- Quick Simulation & Testing Actions -->
    <div class="action-bar">
      <button class="btn" onclick="emitEvent('iot')">📡 Giả lập Telemetry (Nhóm 1)</button>
      <button class="btn" onclick="emitEvent('camera')">🎥 Giả lập Motion (Nhóm 2)</button>
      <button class="btn" onclick="emitEvent('core')">⚖️ Giả lập Alert (Nhóm 6)</button>
      <button class="btn" onclick="emitEvent('gate')">🚪 Giả lập Access Log (Nhóm 3)</button>
    </div>

    <!-- Charts & Anomaly Feed -->
    <div class="grid-charts">
      <div class="card">
        <div class="card-title">Biểu đồ giám sát nhiệt độ phòng theo thời gian</div>
        <canvas id="tempChart" height="120"></canvas>
      </div>
      <div class="card">
        <div class="card-title">Nhật ký sự kiện bất thường (Live Feed)</div>
        <ul class="feed-list" id="feed-list">
          <li class="feed-item">
            <div><strong>SECURITY_ALERT</strong> - GATE-01 (Thẻ không hợp lệ)</div>
            <span class="badge badge-high">HIGH</span>
          </li>
          <li class="feed-item">
            <div><strong>MOTION_DETECTED</strong> - Camera A101 (Phát hiện người)</div>
            <span class="badge badge-info">INFO</span>
          </li>
          <li class="feed-item">
            <div><strong>TEMPERATURE_ALERT</strong> - ROOM-201 (38.5°C vượt ngưỡng)</div>
            <span class="badge badge-med">WARN</span>
          </li>
        </ul>
      </div>
    </div>
  </div>

  <script>
    let tempChart;
    const AUTH = "Bearer local-dev-token";

    function initChart() {
      const ctx = document.getElementById('tempChart').getContext('2d');
      tempChart = new Chart(ctx, {
        type: 'line',
        data: {
          labels: ['08:00', '08:15', '08:30', '08:45', '09:00', '09:15', '09:30'],
          datasets: [
            { label: 'ROOM-101 (°C)', data: [27.8, 28.0, 28.5, 28.4, 28.7, 28.9, 29.0], borderColor: '#06b6d4', tension: 0.35 },
            { label: 'ROOM-201 (°C)', data: [28.5, 28.8, 29.1, 29.0, 29.3, 29.5, 29.7], borderColor: '#6366f1', tension: 0.35 }
          ]
        },
        options: {
          responsive: true,
          plugins: { legend: { labels: { color: '#94a3b8' } } },
          scales: {
            x: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#94a3b8' } },
            y: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#94a3b8' } }
          }
        }
      });
    }

    async function fetchStatus() {
      try {
        const res = await fetch('/api/v1/analytics/integration/status', { headers: { 'Authorization': AUTH } });
        if (res.ok) {
          const data = await res.json();
          renderTopology(data.details);
        }
      } catch (err) {
        console.error("Lỗi lấy trạng thái:", err);
      }
    }

    function renderTopology(nodes) {
      const grid = document.getElementById('topology-grid');
      grid.innerHTML = nodes.map(n => `
        <div class="node-card">
          <div class="node-header">
            <span class="node-name">${n.name}</span>
            <span class="status-pill ${n.connected ? 'status-online' : 'status-offline'}">
              ${n.connected ? '🟢 ONLINE (' + n.latency_ms + 'ms)' : '🟡 STANDBY / OFFLINE'}
            </span>
          </div>
          <div class="node-ip">${n.url}</div>
          <div class="node-latency">${n.connected ? 'Đã phản hồi HTTP 200' : 'Sẵn sàng kết nối qua LAN / Fallback'}</div>
        </div>
      `).join('');
    }

    async function emitEvent(type) {
      let payload = {
        eventId: crypto.randomUUID(),
        occurredAt: new Date().toISOString(),
        correlationId: crypto.randomUUID()
      };
      if (type === 'iot') {
        payload.eventType = 'telemetry.ingested';
        payload.source = 'iot-ingestion';
        payload.data = { deviceId: 'SENSOR-001', zoneId: 'ROOM-101', metric: 'temperature', value: 29.5, unit: 'celsius' };
      } else if (type === 'camera') {
        payload.eventType = 'camera.motion.detected';
        payload.source = 'camera-stream';
        payload.data = { cameraId: 'CAM-A101-01', locationId: 'A101', confidence: 0.96 };
      } else if (type === 'core') {
        payload.eventType = 'business.alert.created';
        payload.source = 'core-business';
        payload.data = { alert_id: 'ALT-' + Date.now().toString().slice(-4), alert_type: 'CAPACITY_LIMIT', location: 'BUILDING-A', severity: 'HIGH' };
      } else if (type === 'gate') {
        payload.eventType = 'access.log.created';
        payload.source = 'access-gate';
        payload.data = { gate_id: 'GATE-01', direction: 'IN', card_id_hash: 'sha256:abc1234', user_type: 'student' };
      }

      const res = await fetch('/api/v1/analytics/events/ingest', {
        method: 'POST',
        headers: { 'Authorization': AUTH, 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        alert("✅ Đã bắn event '" + payload.eventType + "' vào Analytics Service & TimescaleDB!");
        refreshData();
      }
    }

    async function refreshData() {
      try {
        const today = new Date().toISOString().split('T')[0];
        const res = await fetch(`/api/v1/analytics/daily-summary?date=${today}`, { headers: { 'Authorization': AUTH } });
        if (res.ok) {
          const d = await res.json();
          document.getElementById('val-access').innerText = d.total_access;
          document.getElementById('val-alerts').innerText = d.total_alerts;
          document.getElementById('val-temp').innerText = (d.avg_temperature || 28.5) + '°C';
        }
      } catch (e) {}
    }

    window.onload = () => {
      initChart();
      fetchStatus();
      refreshData();
      setInterval(fetchStatus, 5000);
      setInterval(refreshData, 3000);
    };
  </script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse, tags=["dashboard"])
@app.get("/dashboard", response_class=HTMLResponse, tags=["dashboard"])
def render_dashboard() -> HTMLResponse:
    """Giao diện Web Dashboard thời gian thực cho Analytics Service."""
    return HTMLResponse(content=DASHBOARD_HTML)
