"""End-to-end flow in a real browser. Uses the real external services and OpenAI, and removes what it creates.

Screenshots go to e2e/output. They only show news headlines and public-domain NASA photos, so they are safe to publish.
"""
import os
import re

from playwright.sync_api import expect, sync_playwright

URL, OUT = os.environ["BASE_URL"], "output"
PHOTO, CASE = "fixtures/apollo11.jpg", "Apollo 11 archive"
problems: list[str] = []


def shot(page, name: str) -> None:
    page.screenshot(path=f"{OUT}/{name}.png")
    print("ok", name)


def nav(page, name: str) -> None:
    page.get_by_role("navigation").get_by_role("link", name=name).click()


def ask(page, text: str) -> None:
    page.get_by_label("Ask the assistant").fill(text)
    page.get_by_role("button", name="Ask", exact=True).click()


def sign_in(page) -> None:
    page.goto(URL)
    page.get_by_label("Admin password").fill("wrong")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("alert")).to_contain_text("Wrong password")
    page.get_by_label("Admin password").fill(os.environ["ADMIN_PASSWORD"])
    page.get_by_role("button", name="Sign in").click()
    problems.clear()  # the 401s above are expected


def faces(page) -> None:
    nav(page, "Faces")
    page.get_by_label("Add photos (20 at most)").set_input_files(PHOTO)
    expect(page.get_by_role("status")).to_contain_text(re.compile("faces added|already there"), timeout=60000)
    page.get_by_label("Photos (several").set_input_files(PHOTO)
    page.get_by_role("button", name="Face 2,").click(timeout=60000)
    page.get_by_label("Basis for the search").select_option("public_figure")
    page.get_by_label("Justification").fill("Identifying the crew in a NASA archive photo")
    page.get_by_role("button", name="Search this face").click()
    expect(page.get_by_text("very strong similarity")).to_be_visible(timeout=60000)
    page.get_by_text("Action", exact=True).click()
    page.evaluate("scrollTo(0, 0)")
    shot(page, "faces")
    page.get_by_label("Person's name").fill("Apollo 11 astronaut")
    page.get_by_role("button", name="Confirm").click()
    expect(page.get_by_text("Confirmed and added to the graph")).to_be_visible()


def social(page) -> None:
    nav(page, "Social")
    for network in ("Bluesky", "Mastodon", "Hacker News"):
        page.get_by_label(network, exact=True).uncheck()
    page.get_by_label("Keyword, hashtag or phrase").fill('"Apollo 11" OR Artemis')
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.get_by_role("button", name="Add to case").first).to_be_visible(timeout=120000)
    for _ in range(3):
        page.get_by_role("button", name="Add to case").first.click()
        page.wait_for_timeout(400)
    expect(page.get_by_role("button", name="In case")).to_have_count(3)
    shot(page, "social")


def tracking(page) -> None:
    nav(page, "Tracking")
    page.get_by_label("Search craft").fill("THY")
    if not page.locator(".list.scroll button").count():
        page.get_by_label("Search craft").fill("")
    page.locator(".list.scroll button").first.click()
    expect(page.get_by_text("Route prediction")).to_be_visible()
    page.get_by_role("button", name="Find", exact=True).click()
    page.wait_for_timeout(8000)
    shot(page, "tracking")


def assistant(page) -> None:
    ask(page, "Are any military aircraft moving together right now?")
    expect(page.get_by_role("heading", name="Done")).to_be_visible(timeout=180000)
    shot(page, "assistant")
    page.locator(".agent").get_by_role("button", name="Close").click()


def report(page) -> None:
    nav(page, "Graph")
    expect(page.get_by_text(re.compile(r"\d+ entities, \d+ relations"))).to_be_visible()
    page.get_by_label("Select an entity").select_option(index=1)
    page.wait_for_timeout(800)
    shot(page, "graph")
    nav(page, "Cases")
    page.get_by_role("button", name="Write report").click()
    expect(page.locator(".report .md")).to_be_visible(timeout=180000)
    # Other cases of the user must not end up in a published screenshot
    page.evaluate("t => document.querySelectorAll('.split > .stack:first-child .list li').forEach(e => e.textContent.includes(t) || e.remove())", CASE)
    shot(page, "report")


def approval(page) -> None:
    nav(page, "Command")
    ask(page, "What is the news saying about the Artemis program?")
    approve = page.get_by_role("button", name=re.compile("Approve|Run without"))
    expect(approve).to_be_visible(timeout=120000)
    shot(page, "approval")
    approve.click()
    expect(page.get_by_role("heading", name="Done")).to_be_visible(timeout=180000)
    page.locator(".agent").get_by_role("button", name="Close").click()


def language(page) -> None:
    page.get_by_role("button", name="Türkçe").click()
    expect(page.get_by_role("navigation").get_by_role("link", name="Komuta")).to_be_visible()
    page.wait_for_timeout(6000)
    shot(page, "command-tr")
    assert page.evaluate("document.documentElement.lang") == "tr"
    for name in ("Yüz", "Sosyal", "Takip", "Graf", "Vakalar", "Alarmlar", "Denetim"):
        nav(page, name)
        page.wait_for_timeout(500)
        shot(page, f"tr-{name.lower()}")
    page.get_by_role("button", name="English").click()
    expect(page.get_by_role("navigation").get_by_role("link", name="Command")).to_be_visible()


def mobile(page) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    for name in ("Command", "Faces"):
        nav(page, name)
        page.wait_for_timeout(1500)
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= 390, f"{name} overflows on mobile: {width}px"
        shot(page, f"mobile-{name.lower()}")
    page.set_viewport_size({"width": 1440, "height": 900})


CLEANUP = """async (title) => {
  const get = async (p) => (await fetch('/api' + p)).json()
  const mine = (await get('/cases')).find((c) => c.title === title)
  for (const s of await get('/faces/searches?case_id=' + mine.id))
    for (const h of (await get('/faces/searches/' + s.id)).hits)
      await fetch('/api/faces/hits/' + h.id + '/source', { method: 'DELETE' })
  return (await fetch('/api/cases/' + mine.id, { method: 'DELETE' })).status
}"""


def main(page) -> None:
    sign_in(page)
    nav(page, "Cases")
    page.get_by_label("Title").first.fill(CASE)
    page.get_by_label("Purpose and scope").fill("Identify the crew in archive photos and follow current coverage.")
    page.get_by_role("button", name="Create case").click()
    expect(page.locator(".case-pick select option:checked")).to_have_text(CASE)
    try:
        nav(page, "Command")
        expect(page.locator("canvas.maplibregl-canvas")).to_be_visible()
        page.wait_for_timeout(9000)
        shot(page, "command")
        for step in (faces, social, tracking, assistant, report, approval, language):
            step(page)
        nav(page, "Audit")
        expect(page.get_by_role("cell", name="face_search").first).to_be_visible()
        mobile(page)
    finally:
        assert page.evaluate(CLEANUP, CASE) == 200
    assert not problems, "Console errors:\n" + "\n".join(dict.fromkeys(problems))
    print("ALL PASSED")


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="en-GB", timezone_id="Europe/Istanbul")
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    try:
        main(page)
    except Exception:
        page.screenshot(path=f"{OUT}/failure.png")
        print("Console:", problems[:10])
        raise
    finally:
        browser.close()
