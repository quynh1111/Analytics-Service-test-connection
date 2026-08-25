import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

SERVICE_NAME = "core-business"
SERVICE_VERSION = "0.5.0"
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

app = FastAPI(
    title="Smart Campus - Core Business Policy Service (Pair 08)",
    version=SERVICE_VERSION,
    description="Core Business Policy Service evaluating policies and emitting business events.",
)

class PolicyEvaluationRequest(BaseModel):
    policy_type: str = "ACCESS_POLICY"
    location: str = "GATE-01"
    subject_id: str = "STU-2026-001"
    subject_type: str = "student"

class PolicyEvaluationResponse(BaseModel):
    decision_id: str
    decision: str
    policy_type: str
    location: str
    reason: Optional[str] = None
    decided_at: str

@app.api_route("/health", methods=["GET", "HEAD"], tags=["system"])
def health() -> Dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}

@app.post("/api/v1/policies/evaluate", response_model=PolicyEvaluationResponse, tags=["policy"])
def evaluate_policy(req: PolicyEvaluationRequest) -> PolicyEvaluationResponse:
    now_iso = datetime.now(timezone.utc).isoformat()
    return PolicyEvaluationResponse(
        decision_id=f"DEC-{uuid.uuid4().hex[:6].upper()}",
        decision="ALLOW",
        policy_type=req.policy_type,
        location=req.location,
        reason=None,
        decided_at=now_iso,
    )

@app.post("/api/v1/business/emit-alert", tags=["producer"])
async def emit_alert(
    alert_type: str = "CAPACITY_LIMIT",
    location: str = "BUILDING-A",
    severity: str = "MEDIUM",
) -> Dict[str, Any]:
    event_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    correlation_id = str(uuid.uuid4())

    event_payload = {
        "eventId": event_id,
        "eventType": "business.alert.created",
        "occurredAt": now_iso,
        "correlationId": correlation_id,
        "source": SERVICE_NAME,
        "data": {
            "alert_id": f"ALT-{uuid.uuid4().hex[:6].upper()}",
            "alert_type": alert_type,
            "location": location,
            "severity": severity,
            "created_at": now_iso,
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
    uvicorn.run(app, host="0.0.0.0", port=8003)
