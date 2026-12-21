"""FastAPI service for the T08 contract under `/api`, plus the offline M4 interface at `GET /`.

Run with `uvicorn app.api.main:app`. The served app loads graphs and assets once on a background
thread, so the server answers at once: `/api/health` reports 503 `unchecked` while loading and
200 `ready` afterwards (architecture §4.4). Static assets live under `/static`; every other unknown
path keeps the JSON error envelope.
"""

from collections.abc import Callable
from contextlib import asynccontextmanager
import os
from pathlib import Path
import threading

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.errors import (
    ApiError, StrictJSONResponse, api_error_handler, http_error_handler, internal_error_handler, validation_handler,
)
from app.api.service import handle_compare, handle_route, supplied_fields
from app.api.state import DEFAULT_DATA_DIR, AppState, load_app_state, unloaded_state
from app.models import CompareRequest, RouteRequest, SiteId

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
NO_CACHE = {"Cache-Control": "no-cache"}


def create_app(
    data_dir: Path | str | None = None, *, loader: Callable[[Path], AppState] = load_app_state,
    load_in_background: bool = False,
) -> FastAPI:
    directory = Path(data_dir or os.environ.get("JAUNT_DATA_DIR") or DEFAULT_DATA_DIR)

    def load(app: FastAPI) -> None:
        try:
            app.state.jaunt = loader(directory)
        except Exception as exc:  # noqa: BLE001 - readiness must report any startup failure
            failed = unloaded_state(directory)
            app.state.jaunt = AppState(failed.data_dir, "failed", failed.graphs, failed.contexts, None, (),
                                       failure=type(exc).__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if load_in_background:
            threading.Thread(target=load, args=(app,), name="jaunt-startup", daemon=True).start()
        else:
            load(app)
        yield

    app = FastAPI(title="Jaunt elevation-aware pedestrian routing", version="0.4.0", lifespan=lifespan,
                  default_response_class=StrictJSONResponse, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.jaunt = unloaded_state(directory)
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(Exception, internal_error_handler)

    @app.middleware("http")
    async def no_cache_for_ui(request: Request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers.update(NO_CACHE)
        return response

    def state(request: Request) -> AppState:
        return request.app.state.jaunt

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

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


app = create_app(load_in_background=True)
