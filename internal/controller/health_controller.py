import json
from typing import Literal

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from internal.controller.dto import Error, ErrorBody
from internal.controller.errors import error_response
from internal.service.health_service import HealthService


class HealthResponse(BaseModel):
    status: Literal['UP', 'DOWN']
    db: Literal['UP', 'DOWN']
    app_name: str
    version: str
    environment: str
    uptime_seconds: int


class HealthFailure(HealthResponse):
    error: ErrorBody


def create_health_router(health_service: HealthService) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["Health"])

    @router.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK,
                responses={503: {"model": HealthFailure}, 500: {"model": Error}})
    def get_health(request: Request) -> HealthResponse:
        ready = health_service.is_ready()
        body = health_service.get_status(ready)
        if not ready:
            error = error_response(request, 503, 'SERVICE_UNAVAILABLE', 'PostgreSQL is unavailable.')
            return JSONResponse(status_code=503, content={**body, **json.loads(error.body)})
        return HealthResponse(**body)

    return router
