from fastapi import APIRouter

from app.api.routes import auth, cases, clients, connections, dashboard, documents, hearings, intelligence, monitoring, notices, tasks, users, watch

api_router = APIRouter(prefix="/api")
for module in (auth, users, dashboard, cases, clients, tasks, hearings, notices, watch, monitoring, intelligence, connections, documents):
    api_router.include_router(module.router)
