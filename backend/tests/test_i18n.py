import re
import string

import pytest

from app import i18n
from app.agent import llm


@pytest.fixture(autouse=True)
def reset_language():
    yield
    i18n.use("en")


def fields(text: str) -> set:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_every_message_has_a_turkish_version():
    from pathlib import Path
    code = "\n".join(p.read_text() for p in Path(i18n.__file__).parent.rglob("*.py"))
    used = {eval(m) for m in re.findall(r"""\btr\(("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""", code)}
    assert len(used) > 80 and used - set(i18n.TR) == set()


def test_translations_keep_their_placeholders():
    assert [k for k, v in i18n.TR.items() if fields(k) != fields(v)] == []


def test_messages_follow_the_language_header(client):
    assert client.get("/api/cases/999").json()["detail"] == "Case not found"
    assert client.get("/api/cases/999", headers={"x-lang": "tr"}).json()["detail"] == "Vaka bulunamadı"
    assert i18n.language() == "Turkish"
    # An unknown value is ignored
    assert client.get("/api/cases/999", headers={"x-lang": "xx"}).json()["detail"] == "Vaka bulunamadı"


def test_model_is_told_the_output_language(monkeypatch):
    sent = {}

    class Responses:
        def create(self, **kwargs):
            sent.update(kwargs)
            return type("R", (), {"status": "completed", "output_text": "ok"})
    monkeypatch.setattr(llm, "_client", lambda: type("C", (), {"responses": Responses()}))
    i18n.use("tr")
    llm.text("Rules.", "x")
    assert sent["instructions"].endswith("in Turkish.")
