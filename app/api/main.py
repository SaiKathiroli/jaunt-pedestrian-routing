"""FastAPI service for the T08 contract: route, compare, scenarios and health under `/api`.

Run with `uvicorn app.api.main:app`. Graphs and assets load once in the lifespan hook. `GET /` is
left free for the M4 interface.
"""

from collections.abc import Callable
from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.errors import (
    ApiError, StrictJSONResponse, api_error_handler, http_error_handler, internal_error_handler, validation_handler,
)
from app.api.service import handle_compare, handle_route, supplied_fields
from app.api.state import DEFAULT_DATA_DIR, AppState, load_app_state, unloaded_state
from app.models import CompareRequest, RouteRequest, SiteId


def create_app(data_dir: Path | str | None = None, *, loader: Callable[[Path], AppState] = load_app_state) -> FastAPI:
    directory = Path(data_dir or os.environ.get("JAUNT_DATA_DIR") or DEFAULT_DATA_DIR)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.jaunt = loader(directory)
        yield

    app = FastAPI(title="Jaunt elevation-aware pedestrian routing", version="0.3.0", lifespan=lifespan,
                  default_response_class=StrictJSONResponse, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.jaunt = unloaded_state(directory)
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(Exception, internal_error_handler)

    def state(request: Request) -> AppState:
        return request.app.state.jaunt

    @app.post("/api/route")
    def route(body: RouteRequest, request: Request) -> StrictJSONResponse:
        return StrictJSONResponse(handle_route(state(request), body, supplied_fields(body)))

    @app.post("/api/compare")
    def compare(body: CompareRequest, request: Request) -> StrictJSONResponse:
        return StrictJSONResponse(handle_compare(state(request), body, supplied_fields(body)))

    @app.get("/api/scenarios")
    def scenarios(request: Request) -> StrictJSONResponse:
        current = state(request)
        return StrictJSONResponse({"scenarios": list(current.scenarios) if current.ready else []})

    @app.get("/api/health")
    def health(request: Request) -> StrictJSONResponse:
        current = state(request)
        sites = {}
        for site in SiteId:
            graph = current.graphs.get(site)
            context = current.contexts.get(site)
            sites[site.value] = {
                "graph_version": graph.graph_version if graph else None,
                "node_count": graph.metadata.node_count if graph else None,
                "directed_edge_count": graph.metadata.directed_edge_count if graph else None,
                "elevation_status": context.elevation_status if context else "unavailable",
            }
        body = {"status": "ready" if current.ready else "not_ready", "manifest_status": current.manifest_status,
                "sites": sites}
        return StrictJSONResponse(body, status_code=200 if current.ready else 503)

    return app


app = create_app()
