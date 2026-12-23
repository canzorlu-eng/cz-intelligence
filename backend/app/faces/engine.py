"""Face detection and embeddings (insightface buffalo_l, CPU)."""
import io
import threading
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageOps

from ..config import settings
from ..i18n import tr

# Age estimates are off by several years; this margin keeps under-18s from slipping through
MIN_AGE = 21
MAX_SIDE = 1600
MAX_PIXELS = 25_000_000
_lock = threading.Lock()


class BadImage(ValueError):
    pass


@dataclass(frozen=True)
class Face:
    box: tuple[int, int, int, int]
    embedding: np.ndarray
    age: int
    sex: str
    quality: str
    thumb: bytes

    @property
    def minor(self) -> bool:
        return self.age < MIN_AGE


@lru_cache(maxsize=1)
def _model():
    from insightface.app import FaceAnalysis
    model = FaceAnalysis(name=settings.face_model_dir, allowed_modules=["detection", "recognition", "genderage"],
                         providers=["CPUExecutionProvider"])
    model.prepare(ctx_id=-1, det_size=(640, 640))
    return model


def load(data: bytes) -> np.ndarray:
    """Bytes -> BGR array. Applies EXIF rotation and downsizes large images."""
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_PIXELS:
            raise BadImage(tr("The image is too large, 25 megapixels at most"))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except BadImage:
        raise
    except Exception as exc:  # Pillow raises many error types on a broken file
        raise BadImage(tr("Could not read the image")) from exc
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return np.asarray(img)[:, :, ::-1].copy()


def _quality(img: np.ndarray, box, score: float) -> str:
    x1, y1, x2, y2 = box
    side = min(x2 - x1, y2 - y1)
    crop = cv2.resize(cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY), (112, 112))
    sharp = cv2.Laplacian(crop, cv2.CV_64F).var()
    if side >= 100 and sharp >= 60 and score >= 0.7:
        return "good"
    return "fair" if side >= 50 and sharp >= 20 and score >= 0.6 else "poor"


def _thumb(img: np.ndarray, box) -> bytes:
    x1, y1, x2, y2 = box
    pad = int(0.25 * max(x2 - x1, y2 - y1))
    crop = img[max(0, y1 - pad):y2 + pad, max(0, x1 - pad):x2 + pad]
    scale = 160 / max(crop.shape[:2])
    small = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def detect(data: bytes) -> list[Face]:
    """Sorts faces from largest to smallest."""
    img = load(data)
    h, w = img.shape[:2]
    with _lock:
        found = _model().get(img)
    faces = []
    for f in found:
        x1, y1, x2, y2 = (int(v) for v in f.bbox)
        box = (max(0, x1), max(0, y1), min(w, x2), min(h, y2))
        if box[2] - box[0] < 20 or box[3] - box[1] < 20:
            continue
        faces.append(Face(box, np.asarray(f.normed_embedding, dtype=np.float32), int(f.age),
                          "male" if int(f.gender) == 1 else "female", _quality(img, box, float(f.det_score)), _thumb(img, box)))
    return sorted(faces, key=lambda f: -(f.box[2] - f.box[0]) * (f.box[3] - f.box[1]))


# buffalo_l cosine similarity -> 0-100. The thresholds are heuristic, not probabilities.
_COS = (0.0, 0.25, 0.40, 0.55, 0.75, 1.0)
_PCT = (0.0, 40.0, 70.0, 88.0, 97.0, 100.0)


def to_score(cosine: float) -> float:
    return round(float(np.interp(cosine, _COS, _PCT)), 1)


def mean_vector(faces: list[Face]) -> np.ndarray:
    mean = np.mean([f.embedding for f in faces], axis=0)
    return mean / np.linalg.norm(mean)
