"""Serves the made-up feed in samples/ in place of the network."""

from datetime import UTC, datetime

import httpx

from .advice import AdviceLimits
from .client import FplClient
from .projections import ProjectionLimits
from .rules import Limits
from .settings import ROOT

SAMPLES = ROOT / "samples"
SAMPLE_NOW = datetime(2030, 1, 2, 12, 0, tzinfo=UTC)
SAMPLE_TEAM_ID = 1
SAMPLE_LIMITS = Limits(6, 5, ("points hit", "chip", "selling Player165"))
SAMPLE_PROJECTION_LIMITS = ProjectionLimits(6, 5, 2, [["Model A", "Model A Writer"]], 1.5)

SAMPLE_ADVICE_LIMITS = AdviceLimits(2, 0.3, 0.75, 0.5, 2, 0.5, 0.3)


def _respond(request: httpx.Request) -> httpx.Response:
    name = request.url.path.removeprefix("/api/").strip("/").replace("/", "-")
    path = SAMPLES / f"{name}.json"
    if not path.is_file():
        return httpx.Response(404, json={"detail": "Not found."})
    return httpx.Response(200, content=path.read_bytes())


def sample_client() -> FplClient:
    return FplClient(transport=httpx.MockTransport(_respond), clock=lambda: SAMPLE_NOW)
