"""Immutable settings read from environment variables."""
import os
from dataclasses import dataclass, field


def _areas(raw: str) -> tuple[tuple[float, float, int], ...]:
    """'lat,lon,radius;...' -> tuple. Radius in nautical miles, adsb.lol caps it at 250."""
    areas = []
    for part in filter(None, (p.strip() for p in raw.split(";"))):
        lat, lon, radius = part.split(",")
        areas.append((float(lat), float(lon), min(int(radius), 250)))
    return tuple(areas)


def _boxes(raw: str) -> tuple[tuple[float, float, float, float], ...]:
    """'minLat,minLon,maxLat,maxLon;...' -> tuple."""
    return tuple(tuple(float(n) for n in part.split(",")) for part in raw.split(";") if part.strip())


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL"), repr=False)
    admin_password: str = field(default_factory=lambda: _env("ADMIN_PASSWORD"), repr=False)
    session_secret: str = field(default_factory=lambda: _env("SESSION_SECRET"), repr=False)
    searxng_url: str = field(default_factory=lambda: _env("SEARXNG_URL", "http://searxng:8080"))
    openai_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"), repr=False)
    model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-6.2-sol"))
    fast_model: str = field(default_factory=lambda: _env("OPENAI_FAST_MODEL", "gpt-6-luna"))
    facecheck_token: str = field(default_factory=lambda: _env("FACECHECK_API_TOKEN"), repr=False)
    facecheck_testing: bool = field(default_factory=lambda: _env("FACECHECK_TESTING_MODE", "true").lower() != "false")
    search4faces_key: str = field(default_factory=lambda: _env("SEARCH4FACES_API_KEY"), repr=False)
    openwaters_token: str = field(default_factory=lambda: _env("OPENWATERS_TOKEN"), repr=False)
    sea_areas: tuple = field(default_factory=lambda: _boxes(_env("SEA_AREAS", "35,25.5,42.5,37.5")))
    track_areas: tuple = field(default_factory=lambda: _areas(_env("TRACK_AREAS", "39.0,35.0,250")))
    face_model_dir: str = field(default_factory=lambda: _env("FACE_MODEL_DIR", "/models/buffalo_l"))
    background: bool = field(default_factory=lambda: _env("BACKGROUND", "1") == "1")

    def require(self) -> None:
        names = {"DATABASE_URL": self.database_url, "ADMIN_PASSWORD": self.admin_password, "SESSION_SECRET": self.session_secret}
        missing = [n for n, v in names.items() if not v]
        if missing:
            raise RuntimeError(f"Missing in .env: {', '.join(missing)}")
        if len(self.admin_password) < 10 or len(self.session_secret) < 32:
            raise RuntimeError(".env: ADMIN_PASSWORD needs at least 10 characters, SESSION_SECRET at least 32")


settings = Settings()
# Data providers ask for a contact URL or email here; CONTACT is empty by default so nothing personal is sent
USER_AGENT = f"cz-intelligence/1.0 ({_env('CONTACT', 'self-hosted research tool')})"
