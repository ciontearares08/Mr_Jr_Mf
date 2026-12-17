import logging
import subprocess

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from sim.apsim import apsim_models_path

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/sim")


def apsim_version() -> str:
    """Return the version that APSIM `Models --version` prints.

    Raises OSError or subprocess.SubprocessError when APSIM is missing, fails
    or prints no version.
    """
    result = subprocess.run(
        [apsim_models_path(), "--version"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    version = result.stdout.strip()
    if not version:
        raise subprocess.SubprocessError("APSIM printed no version")
    return version


@router.get("/health")
def health_check():
    try:
        version = apsim_version()
    except (OSError, subprocess.SubprocessError):
        logger.exception("APSIM health check failed")
        return JSONResponse(
            status_code=503,
            content={"status": "error", "apsim_version": "unknown"},
        )

    return {"status": "ok", "apsim_version": version}
