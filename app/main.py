import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.api.router import api_router
from app.core.config import settings
from app.core.permissions import refresh_role_perms
from app.db.session import SessionLocal

logger = logging.getLogger("lexmarx")
app = FastAPI(title="Lex & Marx Case Desk API", version="1.0.0")


@app.on_event("startup")
def load_permissions_on_startup():
    with SessionLocal() as db:
        refresh_role_perms(db, force=True)

app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(api_router)


@app.get("/health", tags=["System"])
def health():
    return {"status": "ok"}


@app.exception_handler(IntegrityError)
async def integrity_error(_: Request, exc: IntegrityError):
    logger.warning("Integrity error: %s", exc.orig)
    return JSONResponse(status_code=409, content={"detail": "This change conflicts with existing data."})


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    logger.exception("Unhandled error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server."})
