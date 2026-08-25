import os
import uuid
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

SERVICE_NAME = "access-gate"
SERVICE_VERSION = "0.5.0"
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8000")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "local-dev-token")

app = FastAPI(
    title="Smart Campus - Access Gate Service (Pair 09)",
    version=SERVICE_VERSION,
    description="Access Gate Service verifying card access and emitting access log events.",
)

class CardVerificationRequest(BaseModel):
    gate_id: str = "GATE-01"
    card_id: str = "CARD-998811"
    direction: str = "IN"

class CardVerificationResponse(BaseModel):
    gate_id: str
    access_granted: bool
    direction: str
    user_type: str = "student"
    deny_reason: Optional[str] = None
    timestamp: str

@app.api_route("/health", methods=["GET", "HEAD"], tags=["system"])
def health() -> Dict[str, str]:
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}

@app.post("/api/v1/gates/verify", response_model=CardVerificationResponse, tags=["access"])
def verify_card(req: CardVerificationRequest) -> CardVerificationResponse:
    now_iso = datetime.now(timezone.utc).isoformat()
    return CardVerificationResponse(
        gate_id=req.gate_id,
        access_granted=True,
        direction=req.direction,
        user_type="student",
        deny_reason=None,
        timestamp=now_iso,
    )

@app.post("/api/v1/gates/emit-access", tags=["producer"])
async def emit_access(
    gate_id: str = "GATE-01",
    card_id: str = "CARD-998811",
    direction: str = "IN",
    user_type: str = "student",
    granted: bool = True,
) -> Dict[str, Any]:
    event_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    correlation_id = str(uuid.uuid4())
    card_hash = f"sha256:{hashlib.sha256(card_id.encode()).hexdigest()[:16]}"

    if granted:
        event_type = "access.log.created"
        data_payload = {
            "gate_id": gate_id,
            "direction": direction,
            "card_id_hash": card_hash,
            "user_type": user_type,
            "recorded_at": now_iso,
        }
    else:
        event_type = "access.denied"
        data_payload = {
            "gate_id": gate_id,
            "card_id_hash": card_hash,
            "user_type": user_type,
            "deny_reason": "INVALID_PERMISSION",
            "recorded_at": now_iso,
        }

    event_payload = {
        "eventId": event_id,
        "eventType": event_type,
        "occurredAt": now_iso,
        "correlationId": correlation_id,
        "source": SERVICE_NAME,
        "data": data_payload,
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
    uvicorn.run(app, host="0.0.0.0", port=8004)
