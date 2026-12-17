import logging

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import config, mcp
from .api import auth, documents, hermes, jobs, profile, settings, tracker
from .db import SessionLocal, get_db
from .models import User

log = logging.getLogger("uvicorn.error")
app = FastAPI(title="Job Dashboard", docs_url=None, redoc_url=None, openapi_url=None)
for module in (auth, profile, jobs, tracker, settings, documents, hermes, mcp):
    app.include_router(module.router)


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    return {"ok": True}


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception):
    return JSONResponse({"detail": "Something went wrong on the server. Check the logs with: docker compose logs api"}, 500)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-store")
    return response


with SessionLocal() as _db:
    if _db.query(User).count() == 0:
        log.info("No account yet. Your setup code is: %s", config.SETUP_TOKEN)
