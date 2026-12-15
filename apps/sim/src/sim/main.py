from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sim.routers.health import router as health_router
from sim.routers.model_info import router as model_info_router
from sim.routers.simulate import router as simulate_router
from sim.simulate import BUSY_RETRY_AFTER_SECONDS, SimBusy

app = FastAPI(title="APSIM Simulation")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(model_info_router)
app.include_router(simulate_router)


@app.exception_handler(SimBusy)
async def sim_busy(request: Request, error: SimBusy) -> JSONResponse:
    """503 with Retry-After: nothing ran, so the caller can safely try again later."""
    return JSONResponse(
        status_code=503,
        content={"detail": str(error)},
        headers={"Retry-After": str(BUSY_RETRY_AFTER_SECONDS)},
    )
