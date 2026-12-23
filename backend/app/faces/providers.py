"""Official API clients for paid face search services."""
import base64
import time

from .. import net
from ..config import settings
from ..net import domain_of
from .index import category
from ..i18n import tr

FACECHECK = "https://facecheck.id"
S4F = "https://search4faces.com/api/json-rpc/v1"
S4F_SOURCES = ("vkok_avatar", "vk_wall", "tt_avatar", "ch_avatar", "vkokn_avatar", "sb_photo")
TIMEOUT_S = 180


class ProviderError(RuntimeError):
    pass


def _hit(provider: str, ref: str, score, page: str, image: str | None = None, thumb: bytes | None = None, title: str = "", **meta) -> dict:
    return {"provider": provider, "ref": ref, "score": float(score), "page_url": page, "image_url": image, "thumb": thumb,
            "domain": domain_of(page), "category": category(page), "title": title, "meta": meta}


def _b64(raw: str | None) -> bytes | None:
    if not raw:
        return None
    return base64.b64decode(raw.split(",", 1)[-1])


def facecheck(images: list[bytes]) -> list[dict]:
    if not settings.facecheck_token:
        raise ProviderError(tr("FACECHECK_API_TOKEN is not set"))
    headers = {"accept": "application/json", "Authorization": settings.facecheck_token}
    files = [("images", (f"q{i}.jpg", data, "image/jpeg")) for i, data in enumerate(images[:3])]
    up = net.request("POST", f"{FACECHECK}/api/upload_pic", headers=headers, files=files, follow_redirects=False).json()
    if up.get("error"):
        raise ProviderError(f"FaceCheck: {up['error']}")
    body = {"id_search": up["id_search"], "with_progress": True, "status_only": False, "demo": settings.facecheck_testing}
    deadline = time.monotonic() + TIMEOUT_S
    while time.monotonic() < deadline:
        res = net.request("POST", f"{FACECHECK}/api/search", headers=headers, json=body, follow_redirects=False, max_bytes=50 * 1024 * 1024).json()
        if res.get("error"):
            raise ProviderError(f"FaceCheck: {res['error']}")
        if res.get("output"):
            return [_hit("facecheck", i.get("guid") or i["url"], i["score"], i["url"], thumb=_b64(i.get("base64")),
                         test_mode=settings.facecheck_testing) for i in res["output"]["items"]]
        time.sleep(1)
    raise ProviderError(tr("FaceCheck timed out"))


def _rpc(method: str, params: dict) -> dict:
    res = net.request("POST", S4F, headers={"x-authorization-token": settings.search4faces_key},
                      json={"jsonrpc": "2.0", "method": method, "id": "cz", "params": params}, follow_redirects=False).json()
    if "result" not in res:
        raise ProviderError(f"search4faces: {(res.get('error') or {}).get('message', 'bilinmeyen hata')}")
    return res["result"]


def search4faces(image: bytes, source: str = "vk_wall") -> list[dict]:
    if not settings.search4faces_key:
        raise ProviderError(tr("SEARCH4FACES_API_KEY is not set"))
    if source not in S4F_SOURCES:
        raise ProviderError(tr("Unknown search4faces database: {source}", source=source))
    found = _rpc("detectFaces", {"image": base64.b64encode(image).decode()})
    if not found["faces"]:
        raise ProviderError(tr("search4faces found no face in the image"))
    # hidden=False: profiles hidden by their owners are deliberately not requested
    res = _rpc("searchFace", {"image": found["image"], "face": found["faces"][0], "source": source,
                              "hidden": False, "results": "100", "lang": "en"})
    return [_hit("search4faces", p["profile"] + "#" + str(p.get("photo", "")), p["score"], p["profile"], image=p.get("source"),
                 title=f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(), age=p.get("age"),
                 city=p.get("city"), country=p.get("country"), database=source) for p in res["profiles"]]
