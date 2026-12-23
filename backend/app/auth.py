"""Single admin login: HMAC-signed, HttpOnly cookie."""
import hashlib
import hmac
import time
from collections import deque

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import audit
from .config import settings
from .i18n import tr

COOKIE = "cz_session"
TTL = 12 * 3600
MAX_FAILS, FAIL_WINDOW = 5, 900
_fails: deque[float] = deque(maxlen=MAX_FAILS)
router = APIRouter(prefix="/api")


class Login(BaseModel):
    password: str = Field(max_length=200)


def _sign(expiry: str) -> str:
    return hmac.new(settings.session_secret.encode(), expiry.encode(), hashlib.sha256).hexdigest()


def issue() -> str:
    expiry = str(int(time.time()) + TTL)
    return f"{expiry}.{_sign(expiry)}"


def valid(token: str) -> bool:
    expiry, _, sig = token.partition(".")
    return expiry.isdigit() and hmac.compare_digest(sig.encode(), _sign(expiry).encode()) and int(expiry) > time.time()


def require(request: Request) -> None:
    if not valid(request.cookies.get(COOKIE, "")):
        raise HTTPException(401, tr("Sign in required"))


@router.post("/login")
def login(body: Login, response: Response):
    now = time.time()
    if len(_fails) == MAX_FAILS and now - _fails[0] < FAIL_WINDOW:
        raise HTTPException(429, tr("Too many failed attempts. Try again in 15 minutes."))
    if not hmac.compare_digest(body.password.encode(), settings.admin_password.encode()):
        _fails.append(now)
        audit.log("login_failed")
        raise HTTPException(401, tr("Wrong password"))
    _fails.clear()
    audit.log("login")
    # secure=False: the service is only published on http://127.0.0.1
    response.set_cookie(COOKIE, issue(), max_age=TTL, httponly=True, samesite="strict")
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}
