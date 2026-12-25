import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from . import models  # noqa: F401  (registers tables)
from .config import settings
from .database import Base, SessionLocal, engine
from .errors import DomainError
from .mcp_server import endpoint as mcp_endpoint
from .routers import auth, chat, commerce, profile
from .services.orders import advance_all

log = logging.getLogger("twiggy")


def _tick() -> None:
    with SessionLocal() as db:
        advance_all(db)


async def _simulate_orders() -> None:
    while True:
        await asyncio.sleep(settings.simulator_tick_seconds)
        try:
            await asyncio.to_thread(_tick)
        except Exception:
            log.exception("Order simulator tick failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    task = asyncio.create_task(_simulate_orders())
    async with mcp_endpoint.lifespan():
        yield
    task.cancel()


app = FastAPI(title="Twiggy Commerce API", version="0.5.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type", "Mcp-Protocol-Version",
                                  "Mcp-Session-Id", "Mcp-Method", "Mcp-Name"])
app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(commerce.router)
app.include_router(chat.router)
app.router.routes.append(Route("/mcp", endpoint=mcp_endpoint))


@app.exception_handler(DomainError)
def domain_error(_: Request, exc: DomainError):
    return JSONResponse(exc.as_dict(), status_code=exc.status)


@app.get("/health")
def health():
    return {"status": "ok"}


# Mounted last, so that every API route and /mcp take priority over the files.
if settings.static_dir:
    app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
