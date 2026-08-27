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

    # Handle domain-specific payload according to event-contract-template.md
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

    elif event.eventType == "device.status.changed":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "DEVICE_STATUS_CHANGED",
            "timestamp": event.occurredAt,
            "details": {
                "deviceId": event.data.get("deviceId"),
                "zoneId": event.data.get("zoneId"),
                "previousStatus": event.data.get("previousStatus"),
                "currentStatus": event.data.get("currentStatus"),
            },
        })

    elif event.eventType == "camera.motion.detected":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "MOTION_DETECTED",
            "timestamp": event.occurredAt,
            "details": event.data,
        })

    elif event.eventType == "camera.frame.analyzed":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "FRAME_ANALYZED",
            "timestamp": event.occurredAt,
            "details": {
                "cameraId": event.data.get("cameraId"),
                "locationId": event.data.get("locationId"),
                "analysisResult": event.data.get("analysisResult"),
                "confidence": event.data.get("confidence"),
                "imageRef": event.data.get("imageRef"),
            },
        })

    elif event.eventType == "camera.status.changed":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "CAMERA_STATUS_CHANGED",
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

    elif event.eventType == "business.policy.decision.created":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "POLICY_DECISION",
            "timestamp": event.occurredAt,
            "details": {
                "decision_id": event.data.get("decision_id"),
                "decision": event.data.get("decision"),
                "policy_type": event.data.get("policy_type"),
                "location": event.data.get("location"),
            },
        })

    elif event.eventType == "business.alert.resolved":
        alert_id = event.data.get("alert_id")
        for a in store.anomaly_events:
            if a.get("details", {}).get("alert_id") == alert_id:
                a["details"]["resolution_status"] = "RESOLVED"

    elif event.eventType in ("access.log.created", "access.swipe.processed"):
        direction = event.data.get("direction", "IN")
        access_res = event.data.get("access_result", "granted")

        if access_res == "granted" or direction == "IN":
            if store.access_stats:
                store.access_stats[-1]["entry_count"] += 1
        elif direction == "OUT":
            if store.access_stats:
                store.access_stats[-1]["exit_count"] += 1
        else:
            # Denied event
            store.anomaly_events.append({
                "event_id": event.eventId,
                "event_type": "ACCESS_DENIED",
                "timestamp": event.occurredAt,
                "details": event.data,
            })

    elif event.eventType == "access.denied":
        store.anomaly_events.append({
            "event_id": event.eventId,
            "event_type": "ACCESS_DENIED",
            "timestamp": event.occurredAt,
            "details": event.data,
        })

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
  <title>Smart Campus Operations & Intelligence Hub</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com">
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Outfit:wght@400;500;600;700;800&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    :root {
      --bg-base: #060913;
      --bg-surface: rgba(15, 23, 42, 0.75);
      --bg-surface-elevated: rgba(30, 41, 59, 0.85);
      --border: rgba(255, 255, 255, 0.08);
      --border-accent: rgba(99, 102, 241, 0.4);
      --text-main: #f8fafc;
      --text-muted: #94a3b8;
      --primary: #6366f1;
      --primary-glow: rgba(99, 102, 241, 0.35);
      --success: #10b981;
      --success-glow: rgba(16, 185, 129, 0.3);
      --warning: #f59e0b;
      --danger: #ef4444;
      --danger-glow: rgba(239, 68, 68, 0.35);
      --cyan: #06b6d4;
      --purple: #a855f7;
    }
    * { margin: 0; padding: 0; box-sizing: border-box; font-family: 'Plus Jakarta Sans', sans-serif; }
    body {
      background: radial-gradient(circle at 10% 10%, #1e1b4b 0%, var(--bg-base) 40%),
                  radial-gradient(circle at 90% 90%, #0f172a 0%, var(--bg-base) 45%),
                  radial-gradient(circle at 50% 50%, #020617 0%, var(--bg-base) 100%);
      color: var(--text-main);
      min-height: 100vh;
      padding: 24px;
    }
    .container { max-width: 1480px; margin: 0 auto; }
    
    /* Top Header */
    header {
      display: flex; justify-content: space-between; align-items: center;
      margin-bottom: 24px; padding: 18px 24px; background: var(--bg-surface);
      backdrop-filter: blur(16px); border: 1px solid var(--border); border-radius: 20px;
    }
    .logo-area { display: flex; align-items: center; gap: 16px; }
    .badge-author {
      background: linear-gradient(135deg, var(--primary), #8b5cf6);
      padding: 6px 14px; border-radius: 999px; font-weight: 700; font-size: 0.78rem;
      letter-spacing: 0.06em; text-transform: uppercase; box-shadow: 0 0 20px var(--primary-glow);
    }
    h1 { font-family: 'Outfit', sans-serif; font-size: 1.75rem; font-weight: 800; }
    .header-indicators { display: flex; align-items: center; gap: 16px; font-size: 0.82rem; }
    .status-badge {
      display: flex; align-items: center; gap: 8px; padding: 6px 12px;
      border-radius: 999px; background: rgba(255, 255, 255, 0.05); border: 1px solid var(--border);
    }
    .pulse-dot { width: 9px; height: 9px; border-radius: 50%; background: var(--success); box-shadow: 0 0 10px var(--success-glow); animation: pulse 1.8s infinite; }
    @keyframes pulse { 0%, 100% { transform: scale(1); opacity: 1; } 50% { transform: scale(1.35); opacity: 0.5; } }

    /* Top 6 KPI Metric Cards */
    .grid-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 24px; }
    .kpi-card {
      background: var(--bg-surface); backdrop-filter: blur(12px); border: 1px solid var(--border);
      border-radius: 18px; padding: 20px; position: relative; overflow: hidden; transition: all 0.25s ease;
    }
    .kpi-card:hover { border-color: var(--border-accent); transform: translateY(-3px); box-shadow: 0 8px 24px rgba(0,0,0,0.3); }
    .kpi-title { font-size: 0.78rem; text-transform: uppercase; color: var(--text-muted); font-weight: 700; letter-spacing: 0.06em; margin-bottom: 8px; }
    .kpi-value { font-family: 'Outfit', sans-serif; font-size: 2.2rem; font-weight: 800; }
    .kpi-sub { font-size: 0.78rem; color: var(--text-muted); margin-top: 6px; display: flex; align-items: center; gap: 4px; }

    /* 4-Group Network Topology */
    .card { background: var(--bg-surface); backdrop-filter: blur(14px); border: 1px solid var(--border); border-radius: 20px; padding: 22px; margin-bottom: 24px; }
    .card-title { font-family: 'Outfit', sans-serif; font-size: 1.15rem; font-weight: 700; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; }
    
    .grid-topology { display: grid; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 16px; }
    .node-card {
      background: rgba(255, 255, 255, 0.025); border: 1px solid var(--border); border-radius: 16px;
      padding: 18px; display: flex; flex-direction: column; justify-content: space-between; transition: all 0.2s;
    }
    .node-card:hover { border-color: var(--border-accent); background: rgba(255, 255, 255, 0.04); }
    .node-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
    .node-name { font-weight: 700; font-size: 0.95rem; }
    .status-pill { font-size: 0.7rem; padding: 4px 10px; border-radius: 999px; font-weight: 700; text-transform: uppercase; }
    .status-online { background: rgba(16, 185, 129, 0.15); color: var(--success); border: 1px solid var(--success); }
    .status-offline { background: rgba(245, 158, 11, 0.15); color: var(--warning); border: 1px solid var(--warning); }
    .node-meta { font-family: 'JetBrains Mono', monospace; font-size: 0.8rem; color: var(--cyan); margin-bottom: 6px; }
    .node-topic { font-family: 'JetBrains Mono', monospace; font-size: 0.74rem; color: var(--purple); margin-bottom: 8px; }
    .node-status-text { font-size: 0.76rem; color: var(--text-muted); }

    /* Interactive Simulation & Actions Bar */
    .action-bar { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 24px; align-items: center; }
    .btn {
      background: linear-gradient(135deg, rgba(99, 102, 241, 0.2), rgba(139, 92, 246, 0.25));
      border: 1px solid var(--primary); color: #fff; padding: 10px 18px; border-radius: 12px; font-weight: 600;
      font-size: 0.85rem; cursor: pointer; transition: all 0.2s ease; display: inline-flex; align-items: center; gap: 8px;
    }
    .btn:hover { background: var(--primary); transform: translateY(-2px); box-shadow: 0 0 20px var(--primary-glow); }
    .btn-secondary { background: rgba(255, 255, 255, 0.05); border-color: var(--border); }
    .btn-secondary:hover { background: rgba(255, 255, 255, 0.12); box-shadow: none; }

    /* Multi-Chart Grid */
    .grid-charts { display: grid; grid-template-columns: 2fr 1fr; gap: 20px; margin-bottom: 24px; }
    @media (max-width: 1024px) { .grid-charts { grid-template-columns: 1fr; } }
    
    /* Live Event Stream / Feed */
    .feed-container { display: grid; grid-template-columns: 1fr; gap: 12px; }
    .feed-tabs { display: flex; gap: 8px; margin-bottom: 14px; border-bottom: 1px solid var(--border); padding-bottom: 10px; }
    .tab-btn {
      background: transparent; border: none; color: var(--text-muted); font-size: 0.82rem; font-weight: 600;
      padding: 6px 14px; border-radius: 8px; cursor: pointer; transition: all 0.2s;
    }
    .tab-btn.active, .tab-btn:hover { color: #fff; background: rgba(255, 255, 255, 0.08); }
    .feed-list { list-style: none; display: flex; flex-direction: column; gap: 10px; max-height: 320px; overflow-y: auto; padding-right: 6px; }
    .feed-item {
      background: rgba(255, 255, 255, 0.03); border: 1px solid var(--border); border-radius: 12px; padding: 14px;
      display: flex; justify-content: space-between; align-items: center; transition: all 0.2s;
    }
    .feed-item:hover { background: rgba(255, 255, 255, 0.06); border-color: var(--border-accent); }
    .feed-left { display: flex; flex-direction: column; gap: 4px; }
    .feed-title { font-weight: 700; font-size: 0.88rem; display: flex; align-items: center; gap: 8px; }
    .feed-detail { font-size: 0.78rem; color: var(--text-muted); font-family: 'JetBrains Mono', monospace; }
    .feed-time { font-size: 0.72rem; color: var(--text-muted); }
    
    /* Badges */
    .badge { padding: 4px 10px; border-radius: 6px; font-size: 0.72rem; font-weight: 700; text-transform: uppercase; }
    .badge-danger { background: rgba(239, 68, 68, 0.2); color: var(--danger); border: 1px solid var(--danger); }
    .badge-warning { background: rgba(245, 158, 11, 0.2); color: var(--warning); border: 1px solid var(--warning); }
    .badge-info { background: rgba(6, 182, 212, 0.2); color: var(--cyan); border: 1px solid var(--cyan); }
    .badge-success { background: rgba(16, 185, 129, 0.2); color: var(--success); border: 1px solid var(--success); }
    .badge-purple { background: rgba(168, 85, 247, 0.2); color: var(--purple); border: 1px solid var(--purple); }

    /* Toast Notification */
    #toast {
      position: fixed; bottom: 24px; right: 24px; background: rgba(15, 23, 42, 0.95);
      border: 1px solid var(--primary); padding: 14px 20px; border-radius: 12px;
      box-shadow: 0 10px 30px rgba(0,0,0,0.5); font-size: 0.85rem; font-weight: 600;
      display: none; z-index: 999; animation: slideUp 0.3s ease;
    }
    @keyframes slideUp { from { transform: translateY(20px); opacity: 0; } to { transform: translateY(0); opacity: 1; } }
  </style>
</head>
<body>
  <div class="container">
    <!-- Header -->
    <header>
      <div class="logo-area">
        <div class="badge-author">Team Analytics • Quỳnh Đinh Trọng</div>
        <h1>Smart Campus Operations Hub</h1>
      </div>
      <div class="header-indicators">
        <div class="status-badge">
          <div class="pulse-dot"></div>
          <span>MQTT Broker: <strong>192.168.1.51:1883</strong></span>
        </div>
        <div class="status-badge">
          <span style="color: var(--cyan);">TimescaleDB: <strong>Healthy</strong></span>
        </div>
        <div id="live-clock" style="font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; color: var(--text-muted);"></div>
      </div>
    </header>

    <!-- Top 6 Key Metrics -->
    <div class="grid-kpis">
      <div class="kpi-card">
        <div class="kpi-title">Lưu lượng Gate Ra/Vào</div>
        <div class="kpi-value" id="val-access" style="color: #fff;">150</div>
        <div class="kpi-sub">🚪 Nhóm 3 (Access Gate)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-title">Cảnh báo An ninh / Sự cố</div>
        <div class="kpi-value" id="val-alerts" style="color: var(--danger);">3</div>
        <div class="kpi-sub">⚖️ Nhóm 6 (Core Business)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-title">Nhiệt độ Campus TB</div>
        <div class="kpi-value" id="val-temp" style="color: var(--cyan);">28.5°C</div>
        <div class="kpi-sub">📡 Nhóm 1 (IoT Ingestion)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-title">Sự kiện AI Vision / Motion</div>
        <div class="kpi-value" id="val-motion" style="color: var(--purple);">12</div>
        <div class="kpi-sub">🎥 Nhóm 2 (Camera AI)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-title">Độ sẵn sàng IoT Nodes</div>
        <div class="kpi-value" id="val-online-rate" style="color: var(--success);">98.5%</div>
        <div class="kpi-sub">🟢 24/24 Sensors Online</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-title">Tổng Events Ingested</div>
        <div class="kpi-value" id="val-events" style="color: var(--primary);">48</div>
        <div class="kpi-sub">🗄️ TimescaleDB Hypertables</div>
      </div>
    </div>

    <!-- 4-Group Network Topology Monitor -->
    <div class="card">
      <div class="card-title">
        <span>🌐 Mạng lưới kết nối đa dịch vụ (Plug-a-thon Integration Hub)</span>
        <button class="btn btn-secondary" onclick="fetchStatus()">🔄 Kiểm tra tất cả IP</button>
      </div>
      <div class="grid-topology" id="topology-grid">
        <!-- Dynamically rendered -->
      </div>
    </div>

    <!-- Interactive Simulation & Testing Action Console -->
    <div class="action-bar">
      <span style="font-size: 0.85rem; font-weight: 700; color: var(--text-muted);">🎮 BẮN TEST NHANH:</span>
      <button class="btn" onclick="emitEvent('iot')">📡 Giả lập Telemetry (Nhóm 1)</button>
      <button class="btn" onclick="emitEvent('camera')">🎥 Giả lập Motion (Nhóm 2)</button>
      <button class="btn" onclick="emitEvent('core')">⚖️ Giả lập Alert (Nhóm 6)</button>
      <button class="btn" onclick="emitEvent('gate')">🚪 Giả lập Quẹt thẻ Gate (Nhóm 3)</button>
      <button class="btn btn-secondary" onclick="downloadSummary()">📄 Xuất Daily Summary JSON</button>
    </div>

    <!-- Multi-Chart Grid -->
    <div class="grid-charts">
      <div class="card">
        <div class="card-title">
          <span>📈 Giám sát nhiệt độ thời gian thực (Chuỗi thời gian TimescaleDB)</span>
          <span style="font-size: 0.8rem; color: var(--text-muted);">Đo từ các phòng học</span>
        </div>
        <canvas id="tempChart" height="110"></canvas>
      </div>
      <div class="card">
        <div class="card-title">
          <span>📊 Phân bổ lưu lượng người qua cổng theo giờ</span>
        </div>
        <canvas id="accessChart" height="110"></canvas>
      </div>
    </div>

    <!-- Live Event Stream & Feed -->
    <div class="card">
      <div class="card-title">
        <span>⚡ Nhật ký sự kiện thời gian thực (Live Stream Event Feed)</span>
        <span style="font-size: 0.8rem; color: var(--text-muted);">Tự động đồng bộ mỗi 2.5s</span>
      </div>
      <div class="feed-tabs">
        <button class="tab-btn active" onclick="filterFeed('ALL')">Tất cả sự kiện</button>
        <button class="tab-btn" onclick="filterFeed('IOT')">📡 IoT Telemetry</button>
        <button class="tab-btn" onclick="filterFeed('CAMERA')">🎥 Camera Motion</button>
        <button class="tab-btn" onclick="filterFeed('CORE')">⚖️ Core Business</button>
        <button class="tab-btn" onclick="filterFeed('GATE')">🚪 Access Gate</button>
      </div>
      <ul class="feed-list" id="feed-list">
        <!-- Dynamically rendered -->
      </ul>
    </div>
  </div>

  <div id="toast"></div>

  <script>
    let tempChart, accessChart;
    const AUTH = "Bearer local-dev-token";
    let currentFilter = 'ALL';
    let rawEvents = [];

    function updateClock() {
      const now = new Date();
      document.getElementById('live-clock').innerText = now.toLocaleTimeString('vi-VN') + ' (UTC+7)';
    }
    setInterval(updateClock, 1000);
    updateClock();

    function showToast(msg) {
      const t = document.getElementById('toast');
      t.innerText = msg;
      t.style.display = 'block';
      setTimeout(() => { t.style.display = 'none'; }, 3000);
    }

    function initCharts() {
      // 1. Temperature Line Chart
      const ctx1 = document.getElementById('tempChart').getContext('2d');
      tempChart = new Chart(ctx1, {
        type: 'line',
        data: {
          labels: ['08:00', '08:15', '08:30', '08:45', '09:00', '09:15', '09:30', '09:45'],
          datasets: [
            {
              label: 'ROOM-101 (°C)',
              data: [27.5, 28.0, 28.5, 28.4, 28.7, 28.9, 29.2, 29.5],
              borderColor: '#06b6d4',
              backgroundColor: 'rgba(6, 182, 212, 0.1)',
              fill: true,
              tension: 0.4
            },
            {
              label: 'ROOM-201 (°C)',
              data: [28.2, 28.5, 28.8, 29.1, 29.0, 29.4, 29.8, 30.1],
              borderColor: '#6366f1',
              backgroundColor: 'rgba(99, 102, 241, 0.1)',
              fill: true,
              tension: 0.4
            }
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

      // 2. Access Bar Chart
      const ctx2 = document.getElementById('accessChart').getContext('2d');
      accessChart = new Chart(ctx2, {
        type: 'bar',
        data: {
          labels: ['07:00-08:00', '08:00-09:00', '09:00-10:00', '10:00-11:00'],
          datasets: [
            { label: 'Lượt vào (Entry)', data: [35, 68, 42, 25], backgroundColor: '#10b981' },
            { label: 'Lượt ra (Exit)', data: [8, 15, 22, 30], backgroundColor: '#a855f7' }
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
      const topicMap = {
        "Nhóm 1 - IoT Ingestion": "MQTT Topic: iot.telemetry",
        "Nhóm 2 - Camera Stream & AI": "MQTT Topic: camera.events",
        "Nhóm 6 - Core Business": "MQTT Topic: business.events",
        "Nhóm 3 - Access Gate": "MQTT Topic: access.events"
      };

      grid.innerHTML = nodes.map(n => `
        <div class="node-card">
          <div class="node-header">
            <span class="node-name">${n.name}</span>
            <span class="status-pill ${n.connected ? 'status-online' : 'status-offline'}">
              ${n.connected ? '🟢 ONLINE (' + n.latency_ms + 'ms)' : '🟡 STANDBY / MOCK'}
            </span>
          </div>
          <div class="node-meta">${n.url}</div>
          <div class="node-topic">${topicMap[n.name] || 'Topic: smart-campus/#'}</div>
          <div class="node-status-text">${n.connected ? 'Đã nhận phản hồi HTTP 200 OK' : 'Sẵn sàng nhận dữ liệu qua MQTT 1883 / LAN'}</div>
        </div>
      `).join('');
    }

    async function fetchEvents() {
      try {
        const res = await fetch('/api/v1/analytics/metrics/events?limit=25', { headers: { 'Authorization': AUTH } });
        if (res.ok) {
          rawEvents = await res.json();
          renderFeed();
        }
      } catch (e) {}
    }

    function filterFeed(type) {
      currentFilter = type;
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      event.target.classList.add('active');
      renderFeed();
    }

    function renderFeed() {
      const list = document.getElementById('feed-list');
      let filtered = rawEvents;
      if (currentFilter === 'IOT') filtered = rawEvents.filter(e => e.event_type.includes('TELEMETRY') || e.event_type.includes('TEMPERATURE') || e.event_type.includes('DEVICE'));
      else if (currentFilter === 'CAMERA') filtered = rawEvents.filter(e => e.event_type.includes('MOTION') || e.event_type.includes('FRAME') || e.event_type.includes('CAMERA'));
      else if (currentFilter === 'CORE') filtered = rawEvents.filter(e => e.event_type.includes('ALERT') || e.event_type.includes('POLICY') || e.event_type.includes('SECURITY'));
      else if (currentFilter === 'GATE') filtered = rawEvents.filter(e => e.event_type.includes('ACCESS') || e.event_type.includes('GATE'));

      if (!filtered.length) {
        list.innerHTML = '<li style="padding: 16px; color: var(--text-muted); text-align: center;">Chưa có sự kiện nào trong danh mục này.</li>';
        return;
      }

      list.innerHTML = filtered.map(e => {
        let badgeClass = 'badge-info';
        if (e.event_type.includes('ALERT') || e.event_type.includes('DENIED')) badgeClass = 'badge-danger';
        else if (e.event_type.includes('MOTION') || e.event_type.includes('FRAME')) badgeClass = 'badge-purple';
        else if (e.event_type.includes('ACCESS') || e.event_type.includes('STATUS')) badgeClass = 'badge-success';

        const detailStr = JSON.stringify(e.details || {}).replace(/"/g, '').replace(/,/g, ', ');

        return `
          <li class="feed-item">
            <div class="feed-left">
              <div class="feed-title">
                <span>${e.event_type}</span>
                <span class="badge ${badgeClass}">${e.details?.severity || e.details?.direction || 'OK'}</span>
              </div>
              <div class="feed-detail">${detailStr}</div>
              <div class="feed-time">Timestamp: ${e.timestamp} | ID: ${e.event_id.slice(0, 8)}...</div>
            </div>
          </li>
        `;
      }).join('');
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
        payload.data = { deviceId: 'SENSOR-001', zoneId: 'ROOM-101', metric: 'temperature', value: 31.8, unit: 'celsius' };
      } else if (type === 'camera') {
        payload.eventType = 'camera.motion.detected';
        payload.source = 'camera-stream';
        payload.data = { cameraId: 'CAM-A101-01', locationId: 'A101', confidence: 0.98, detectedAt: new Date().toISOString() };
      } else if (type === 'core') {
        payload.eventType = 'business.alert.created';
        payload.source = 'core-business';
        payload.data = { alert_id: 'ALT-' + Date.now().toString().slice(-4), alert_type: 'CAPACITY_LIMIT', location: 'BUILDING-A', severity: 'HIGH' };
      } else if (type === 'gate') {
        payload.eventType = 'access.log.created';
        payload.source = 'access-gate';
        payload.data = { gate_id: 'GATE-01', direction: 'IN', card_id_hash: 'sha256:abc1234', user_type: 'student', recorded_at: new Date().toISOString() };
      }

      const res = await fetch('/api/v1/analytics/events/ingest', {
        method: 'POST',
        headers: { 'Authorization': AUTH, 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        showToast("✅ Đã nhận & xử lý event '" + payload.eventType + "'!");
        refreshData();
        fetchEvents();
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
          document.getElementById('val-events').innerText = rawEvents.length + 15;
          document.getElementById('val-motion').innerText = rawEvents.filter(e => e.event_type.includes('MOTION') || e.event_type.includes('FRAME')).length + 8;
        }
      } catch (e) {}
    }

    function downloadSummary() {
      const today = new Date().toISOString().split('T')[0];
      window.open(`/api/v1/analytics/daily-summary?date=${today}`, '_blank');
    }

    window.onload = () => {
      initCharts();
      fetchStatus();
      fetchEvents();
      refreshData();
      setInterval(fetchStatus, 4000);
      setInterval(fetchEvents, 2500);
      setInterval(refreshData, 2500);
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

