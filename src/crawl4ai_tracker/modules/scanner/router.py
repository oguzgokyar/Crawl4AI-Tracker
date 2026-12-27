"""Scanner & CAPTCHA Gate API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from ..deps import get_scanner
from .orchestrator import ScanOrchestrator
from .schemas import CaptchaStatusResponse, ScanStartRequest, ScanStatusResponse

router = APIRouter(prefix="/scanner", tags=["scanner"])


@router.get("/status", response_model=ScanStatusResponse)
async def get_status(scanner: ScanOrchestrator = Depends(get_scanner)) -> ScanStatusResponse:
    return scanner.get_status()


@router.post("/start", response_model=ScanStatusResponse)
async def start_scan(
    body: ScanStartRequest, scanner: ScanOrchestrator = Depends(get_scanner)
) -> ScanStatusResponse:
    return await scanner.start_manual_scan(body)


@router.post("/stop", response_model=ScanStatusResponse)
async def stop_scan(scanner: ScanOrchestrator = Depends(get_scanner)) -> ScanStatusResponse:
    return await scanner.stop_scan()


@router.post("/clear", response_model=ScanStatusResponse)
async def clear_logs(scanner: ScanOrchestrator = Depends(get_scanner)) -> ScanStatusResponse:
    return await scanner.clear_logs()


@router.get("/captcha/status", response_model=CaptchaStatusResponse)
async def captcha_status(scanner: ScanOrchestrator = Depends(get_scanner)) -> CaptchaStatusResponse:
    return scanner.get_captcha_status()


@router.post("/captcha/launch")
async def captcha_launch(scanner: ScanOrchestrator = Depends(get_scanner)) -> dict[str, Any]:
    return await scanner.launch_captcha_solver()


@router.post("/captcha/resolve")
async def captcha_resolve(scanner: ScanOrchestrator = Depends(get_scanner)) -> dict[str, Any]:
    return await scanner.resolve_captcha_and_resume()
