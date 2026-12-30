import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.app.auth.routes import router as auth_router
from backend.app.core.config import settings
from backend.app.core.db import engine, init_db
from backend.app.core.health import ServiceStatus, health_checker
from backend.app.core.logging import get_logger
from backend.app.core.rate_limit import redis_client
from backend.app.merchants.routes import router as merchants_router
from backend.app.notifications.routes import router as notifications_router
from backend.app.payments.checkout import router as checkout_router
from backend.app.payments.routes import router as payments_router
from backend.app.payouts.routes import router as payouts_router
from backend.app.staff.console import router as console_router
from backend.app.staff.holidays import router as staff_holidays_router
from backend.app.staff.money import router as staff_money_router
from backend.app.staff.papers import router as staff_papers_router
from backend.app.staff.payouts import router as staff_payouts_router
from backend.app.staff.routes import router as staff_router
from backend.app.staff.shops import router as staff_shops_router

logger = get_logger()


async def startup_health_check(timeout: float = 90.0) -> bool:
    try:
        async with asyncio.timeout(timeout):
            retry_intervals = [1, 2, 5, 10, 15]
            start_time = time.time()

            while True:
                is_healthy = await health_checker.wait_for_services()
                if is_healthy:
                    return True
                elapsed = time.time() - start_time
                if elapsed >= timeout:
                    logger.error("Services failed health check during startup")
                    return False
                wait_time = retry_intervals[
                    min(len(retry_intervals) - 1, int(elapsed / 10))
                ]
                logger.warning(
                    f"Services not healthy, waiting {wait_time}s before retry"
                )
                await asyncio.sleep(wait_time)
    except asyncio.TimeoutError:
        logger.error(f"Health check timed out after {timeout} seconds")
        return False
    except Exception as e:
        logger.error(f"Error during startup health check: {e}")
        return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await init_db()
        logger.info("Database initialized successfully")

        await health_checker.add_service("database", health_checker.check_database)
        await health_checker.add_service("celery", health_checker.check_celery)
        await health_checker.add_service("redis", health_checker.check_redis)

        if not await startup_health_check():
            raise RuntimeError("Critical services failed to start")

        if not settings.ENCRYPTION_KEY:
            logger.error(
                "ENCRYPTION_KEY is missing from the private settings file, so staff can't "
                "sign in and businesses can't send their papers. The README says how to "
                "make one"
            )

        logger.info("All services initialized and healthy")
        yield
    except Exception as e:
        logger.error(f"Application startup failed: {e}")
        await engine.dispose()
        await health_checker.cleanup()
        raise
    finally:
        logger.info("Shutting down")
        await redis_client.aclose()
        await engine.dispose()
        await health_checker.cleanup()


app = FastAPI(
    title=settings.SITE_NAME,
    docs_url=f"{settings.API_V1_STR}/docs",
    redoc_url=f"{settings.API_V1_STR}/redoc",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)


@app.get("/health", response_model=dict)
async def health_check():
    try:
        health_status = await health_checker.check_all_services()

        if health_status["status"] == ServiceStatus.HEALTHY:
            status_code = status.HTTP_200_OK
        elif health_status["status"] == ServiceStatus.DEGRADED:
            status_code = status.HTTP_206_PARTIAL_CONTENT
        else:
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE

        return JSONResponse(status_code=status_code, content=health_status)
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": ServiceStatus.UNHEALTHY},
        )


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.opt(exception=exc).error(f"{request.method} {request.url.path} failed")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": {
                "status": "error",
                "message": "Something went wrong",
                "action": "Please try again later",
            }
        },
    )


api_router = APIRouter(prefix=settings.API_V1_STR)
api_router.include_router(auth_router)
api_router.include_router(staff_router)
api_router.include_router(console_router)
api_router.include_router(staff_shops_router)
api_router.include_router(staff_payouts_router)
api_router.include_router(staff_papers_router)
api_router.include_router(staff_holidays_router)
api_router.include_router(staff_money_router)
api_router.include_router(merchants_router)
api_router.include_router(payments_router)
api_router.include_router(checkout_router)
api_router.include_router(payouts_router)
api_router.include_router(notifications_router)
app.include_router(api_router)
