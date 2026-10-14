"""API Middleware for Request Tracing, Latency Timing, and Error Handling."""

import logging
import time
import uuid
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = logging.getLogger("api.middleware")


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Assigns or propagates an X-Correlation-ID for request lifecycle observability."""

    async def dispatch(self, request: Request, call_next) -> Response:
        correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
        request.state.correlation_id = correlation_id

        start_time = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Process-Time-Ms"] = str(duration_ms)

        logger.info(
            f"method={request.method} path={request.url.path} status={response.status_code} "
            f"latency_ms={duration_ms} correlation_id={correlation_id}"
        )
        return response
