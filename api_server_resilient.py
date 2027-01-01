"""
Iceberg API Server (Resilient + TLS + API Key Auth)

With SSL/HTTPS and API key authentication
"""

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import PlainTextResponse, JSONResponse
import uvicorn
import os
from datetime import datetime, timezone

from resilient_harness import ResilientHarness
from operational_resilience import setup_logging, export_alert_rules
from grafana_dashboard import generate_dashboard_json
from api_key_auth import api_key_manager, require_api_key

logger = setup_logging("APIServer")

app = FastAPI(
    title="Iceberg IVR Platform (Resilient + TLS + Auth)",
    description="Self-healing IVR with TLS and API key authentication",
    version="1.0.0"
)


def _require_env(name: str) -> str:
    """Read a required secret from the environment. There is no default: a
    well-known fallback password would let a misconfigured deployment
    connect with a guessable credential."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is not set")
    return value


def _require_ledger_login() -> None:
    """The ledger opens with its restricted account only. The database owner's
    login is never read here: scripts/bootstrap_ledger.py in the kernel is the
    one step that uses it (DEPENDENCIES.md, "Running it in production")."""
    _require_env("ICEBERG_LEDGER_RUNTIME_USER")
    _require_env("ICEBERG_LEDGER_RUNTIME_PASSWORD")


# One explicit local-development switch. With it on, the server may run with no
# real API key and over plain HTTP. With it off (the default), it refuses both.
DEV_SWITCH = "ICEBERG_ALLOW_INSECURE_DEV"


def insecure_dev_allowed(environ=None) -> bool:
    environ = os.environ if environ is None else environ
    return str(environ.get(DEV_SWITCH, "")).strip().lower() in ("1", "true", "yes")


def require_real_api_keys(environ=None) -> None:
    """Refuse to start without an operator-supplied API key.

    The key manager makes up a throwaway development key when
    ICEBERG_API_KEYS is empty; that key must never guard a real server.
    """
    environ = os.environ if environ is None else environ
    if insecure_dev_allowed(environ):
        return
    configured = [pair for pair in str(environ.get("ICEBERG_API_KEYS", "")).split(",")
                  if ":" in pair and pair.split(":", 1)[0].strip()]
    if not configured:
        raise RuntimeError(
            "ICEBERG_API_KEYS is not set (or holds no key:name pair), so the server would run on a "
            f"made-up development key. Set ICEBERG_API_KEYS=key:name, or set {DEV_SWITCH}=1 for local development only.")


def require_tls(use_tls: bool, environ=None) -> None:
    """Refuse to serve plain HTTP unless the local-development switch is on."""
    if not use_tls and not insecure_dev_allowed(environ):
        raise RuntimeError(
            "No TLS certificate and key were found, and this server will not serve plain HTTP. "
            f"Provide CERT_FILE and KEY_FILE, or set {DEV_SWITCH}=1 for local development only.")


harness = None

@app.on_event("startup")
async def startup():
    global harness

    require_real_api_keys()
    _require_ledger_login()

    config = {
        "postgres_host": os.getenv("POSTGRES_HOST", "localhost"),
        "postgres_port": int(os.getenv("POSTGRES_PORT", 5432)),
        "postgres_db": os.getenv("POSTGRES_DB", "iceberg"),
        "claude_api_key": os.getenv("CLAUDE_API_KEY"),
        "twilio_account_sid": os.getenv("TWILIO_ACCOUNT_SID"),
        "twilio_api_key": os.getenv("TWILIO_API_KEY"),
        "twilio_api_secret": os.getenv("TWILIO_API_SECRET"),
    }
    
    # require_cassette_binding is hardcoded True, not read from env --
    # same posture as sentinel_worker.py and ICEBERG_LEDGER_RUNTIME_USER:
    # this is a real production entrypoint, no fallback that lets it
    # start ungoverned by an operator forgetting to set a flag.
    harness = ResilientHarness(config, require_cassette_binding=True)
    logger.info("Resilient harness initialized (TLS + API key auth enabled)")

@app.on_event("shutdown")
async def shutdown():
    global harness
    if harness:
        harness.shutdown()

@app.get("/health")
async def health():
    """Public health check (no auth required)"""
    if harness is None:
        raise HTTPException(status_code=503, detail="Harness not initialized")
    
    health_status = harness.get_health()
    
    if health_status["overall"] == "healthy":
        return health_status
    elif health_status["overall"] == "degraded":
        return JSONResponse(status_code=200, content=health_status)
    else:
        raise HTTPException(status_code=503, detail=health_status)

@app.get("/metrics")
async def metrics(api_key: dict = Depends(require_api_key)):
    """Prometheus metrics endpoint (requires API key)"""
    if harness is None:
        raise HTTPException(status_code=503, detail="Harness not initialized")
    
    logger.info(f"Metrics request from {api_key['name']}")
    return PlainTextResponse(harness.export_metrics())

@app.get("/status")
async def status(api_key: dict = Depends(require_api_key)):
    """System status with health (requires API key)"""
    if harness is None:
        raise HTTPException(status_code=503, detail="Harness not initialized")
    
    health = harness.get_health()
    
    logger.info(f"Status request from {api_key['name']}")
    
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "health": health,
        "protocol": "HTTPS/TLS",
        "authenticated_as": api_key['name']
    }

@app.get("/alerts")
async def alerts(api_key: dict = Depends(require_api_key)):
    """Prometheus alert rules (requires API key)"""
    logger.info(f"Alert rules request from {api_key['name']}")
    return PlainTextResponse(export_alert_rules())

@app.get("/dashboard")
async def dashboard(api_key: dict = Depends(require_api_key)):
    """Grafana dashboard JSON (requires API key)"""
    logger.info(f"Dashboard request from {api_key['name']}")
    return JSONResponse(content={"dashboard": generate_dashboard_json()})

@app.post("/process")
async def process_call(call: dict, api_key: dict = Depends(require_api_key)):
    """Process single call with resilience (requires API key)"""
    if harness is None:
        raise HTTPException(status_code=503, detail="Harness not initialized")
    
    try:
        logger.info(f"Processing call from {api_key['name']}: {call.get('sid')}")
        result = harness.process_call(call)
        # A call the governance gate blocked is not a success. The status
        # stays 200 and the result body is unchanged.
        blocked = isinstance(result, dict) and bool(result.get("governance_blocked"))
        return {
            "success": not blocked,
            "result": result,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "authenticated_as": api_key['name']
        }
    except Exception as e:
        logger.error(f"Call processing failed: {e}", extra={"extra_data": {"error": str(e)}})
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/batch")
async def process_batch(batch: dict, api_key: dict = Depends(require_api_key)):
    """Process batch with resilience (requires API key)"""
    if harness is None:
        raise HTTPException(status_code=503, detail="Harness not initialized")
    
    try:
        calls = batch.get("calls", [])
        if not calls:
            raise ValueError("No calls provided")
        
        logger.info(f"Processing batch from {api_key['name']}: {len(calls)} calls")
        summary = harness.process_batch(calls)
        return {
            "success": True,
            "summary": summary,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "authenticated_as": api_key['name']
        }
    except Exception as e:
        logger.error(f"Batch processing failed: {e}", extra={"extra_data": {"error": str(e)}})
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/ledger")
async def get_ledger(api_key: dict = Depends(require_api_key)):
    """Get ledger entries (requires API key)"""
    if harness is None or not harness.harness or not harness.harness.ledger:
        raise HTTPException(status_code=503, detail="Ledger not available")
    
    try:
        logger.info(f"Ledger access from {api_key['name']}")
        entries = harness.harness.ledger.get_entries(limit=10)
        return {"entries": entries, "count": len(entries)}
    except Exception as e:
        logger.error(f"Ledger retrieval failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/verify")
async def verify_ledger(api_key: dict = Depends(require_api_key)):
    """Verify ledger integrity (requires API key)"""
    if harness is None:
        raise HTTPException(status_code=503, detail="Harness not initialized")
    
    logger.info(f"Ledger verification from {api_key['name']}")
    return harness.verify_ledger()

if __name__ == "__main__":
    port = int(os.getenv("PORT", 9090))
    
    # TLS configuration
    cert_file = os.getenv("CERT_FILE", "./certs/cert.pem")
    key_file = os.getenv("KEY_FILE", "./certs/key.pem")
    
    # Check if certs exist
    if not os.path.exists(cert_file) or not os.path.exists(key_file):
        print(f"⚠️  TLS certificates not found at {cert_file} and {key_file}")
        print("To enable TLS, generate certs with:")
        print('  mkdir -p certs && openssl req -x509 -newkey rsa:4096 -nodes -out certs/cert.pem -keyout certs/key.pem -days 365 -subj "/C=US/ST=State/L=City/O=Iceberg/CN=localhost"')
        use_tls = False
    else:
        use_tls = True
        print(f"✓ Using TLS certificates: {cert_file}, {key_file}")
    
    try:
        require_tls(use_tls)
        require_real_api_keys()
    except RuntimeError as exc:
        raise SystemExit(f"refusing to start: {exc}")
    if not use_tls:
        print(f"⚠️  {DEV_SWITCH} is on: serving plain HTTP (local development only)")
    print(f"✓ API key authentication enabled ({len(api_key_manager.keys)} keys loaded)")
    
    # Run server
    if use_tls:
        uvicorn.run(
            app,
            host="0.0.0.0",  # nosec B104 -- containerized deployment: must bind all interfaces to be reachable from outside the container (see docker-compose.yml)
            port=port,
            ssl_certfile=cert_file,
            ssl_keyfile=key_file,
            log_level="info"
        )
    else:
        uvicorn.run(
            app,
            host="0.0.0.0",  # nosec B104 -- containerized deployment: must bind all interfaces to be reachable from outside the container (see docker-compose.yml)
            port=port,
            log_level="info"
        )
