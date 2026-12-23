from . import db


def log(action: str, **detail) -> None:
    db.rows("INSERT INTO audit (action, detail) VALUES (%s, %s)", (action, db.js(detail)))
