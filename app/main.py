import logging
import re
import traceback
from contextlib import asynccontextmanager

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import guard
from app.accounts import router as accounts
from app.advisor.routes import router as advisor
from app.archive import router as archive
from app.auth import router as auth
from app.client_errors import router as client_errors
from app.config import settings
from app.family import router as family
from app.finance import router as finance
from app.identity_changes import router as identity_changes
from app.learning import router as learning
from app.monitoring import observe
from app.monitoring import router as monitoring
from app.news import router as news
from app.openfinance.routes import router as openfinance
from app.planning import router as planning
from app.pluggy import router as pluggy
from app.privacy import router as privacy
from app.reports import router as reports
from app.reversals import router as reversals
from app.security import limit
from app.statement_imports import router as statement_imports

logger = logging.getLogger("expenses_diary")

@asynccontextmanager
async def lifespan(application):
    application.state.admission = anyio.CapacityLimiter(settings.api_max_inflight)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Caderneta",
    version="5.3.1",
    docs_url="/docs" if settings.environment != "production" else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.environment != "production" else None,
)



# Enforce actual streamed body size, not just the untrusted Content-Length header.
class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # Upload route authenticates and acquires a shared lease BEFORE reading the body.
        if scope.get("path") == "/imports/preview" and scope.get("method") == "POST":
            return await self.app(scope, receive, send)
        maximum = 512 * 1024 if (
            scope.get("method") == "POST"
            and re.fullmatch(r"/imports/[0-9a-fA-F-]{36}/confirm|/openfinance/webhook", scope.get("path", ""))
        ) else 16384
        body = bytearray()
        try:
            # A total deadline prevents an endless trickle of sub-limit/empty chunks.
            with anyio.fail_after(10):
                while True:
                    msg = await receive()
                    if msg["type"] == "http.disconnect":
                        return
                    chunk = msg.get("body", b"")
                    if len(body) + len(chunk) > maximum:
                        return await JSONResponse(
                            {"detail": "Requisição muito grande"}, status_code=413
                        )(scope, receive, send)
                    body.extend(chunk)
                    if not msg.get("more_body", False):
                        break
        except TimeoutError:
            return await JSONResponse(
                {"detail": "Tempo limite para receber a requisição"}, status_code=408
            )(scope, receive, send)
        if body[:1] in (b"{", b"[") and guard.too_deep(body):
            await run_in_threadpool(guard.note, "malformed", (scope.get("client") or ("unknown",))[0])
            return await JSONResponse({"detail": "Dados inválidos"}, status_code=400)(scope, receive, send)
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


app.add_middleware(BodyLimit)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.url.path in {"/health/live","/health/ready","/health/worker","/internal/metrics"}:
        return security_headers(await call_next(request))
    if guard.PUBLIC.match(request.url.path) and await run_in_threadpool(guard.blocked, guard.origin(request)):
        return security_headers(JSONResponse(
            {"detail": "Acesso temporariamente bloqueado por segurança. Tente novamente em uma hora."},
            status_code=429, headers={"Retry-After": "3600"},
        ))
    limiter = request.app.state.admission
    acquired = False
    with anyio.move_on_after(settings.admission_timeout):
        await limiter.acquire()
        acquired = True
    if not acquired:
        return security_headers(JSONResponse(
            {"detail": "Muitas solicitações simultâneas. Tente novamente."},
            status_code=429, headers={"Retry-After": "1"},
        ))
    try:
        response = await guarded_response(request, call_next)
        route = request.scope.get("route")
        kind = guard.classify(request.method, request.url.path, response.status_code, getattr(route, "path", None))
        if kind:
            await run_in_threadpool(guard.note, kind, guard.origin(request))
        return response
    finally:
        limiter.release()


async def guarded_response(request, call_next):
    try:
        await run_in_threadpool(
            limit, "ip", request.client.host if request.client else "unknown", 300, 60
        )
        response = await call_next(request)
    except HTTPException as e:
        response = JSONResponse({"detail": e.detail}, status_code=e.status_code, headers=e.headers)
    except SQLAlchemyError as exc:
        logger.warning("Request guard database error type=%s", type(exc).__name__)
        response = JSONResponse({"detail": "Serviço temporariamente indisponível"},
                                status_code=503, headers={"Retry-After": "1"})
    except Exception as exc:
        # Log route, method, exception type and traceback frames without request data.
        logger.error(
            "Unhandled API error method=%s path=%s type=%s\\n%s",
            request.method,
            request.scope.get("route").path if request.scope.get("route") else "<unmatched>",
            type(exc).__name__,
            "".join(traceback.format_tb(exc.__traceback__)),
        )
        response = JSONResponse(
            {"detail": "Erro interno. Tente novamente mais tarde."}, status_code=500
        )
    return security_headers(response)


def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    if settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    # Never echo raw rejected input (passwords, OTPs, tokens).
    return JSONResponse(
        {
            "detail": "Dados inválidos",
            "fields": [
                {"field": ".".join(map(str, e["loc"])), "type": e["type"]} for e in exc.errors()
            ],
        },
        status_code=422,
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    return JSONResponse({"detail": "Serviço temporariamente indisponível"}, status_code=503)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(monitoring)
app.middleware("http")(observe)
app.include_router(auth)
app.include_router(archive)
app.include_router(family)
app.include_router(finance)
app.include_router(reversals)
app.include_router(planning)
app.include_router(client_errors)
app.include_router(news)
app.include_router(learning)
app.include_router(accounts)
app.include_router(reports)
app.include_router(privacy)
app.include_router(identity_changes)
app.include_router(statement_imports)

app.include_router(pluggy)
app.include_router(openfinance)
app.include_router(advisor)


# Outer validation rejects invalid hosts before database-backed request limits.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    expose_headers=["Retry-After", "X-Error-Code"],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Device-ID", "X-Device-Name"],
)
