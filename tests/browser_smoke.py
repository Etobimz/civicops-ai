"""Real Chromium smoke checks on a disposable fictional database.

Run with: python -m pip install playwright; python -m playwright install chromium;
python tests/browser_smoke.py
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def check_home_order(page, notice=False):
    expect(page.locator("#services .service")).to_have_count(6)
    expect(page.locator("#public-notice")).to_be_visible() if notice else expect(page.locator("#public-notice")).to_be_hidden()
    bubble = page.get_by_role("button", name="Ask Haven", exact=True)
    expect(bubble).to_have_attribute("aria-expanded", "false")
    expect(page.locator("#haven-panel")).to_be_hidden()
    position = bubble.bounding_box()
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    assert page.evaluate("scrollY > 0")
    assert bubble.bounding_box() == position
    assert position["x"] > 280 and position["y"] > 700
    page.evaluate("window.scrollTo(0, 0)")
    if notice:
        assert page.evaluate("document.querySelector('#public-notice').getBoundingClientRect().top < document.querySelector('#services').getBoundingClientRect().top")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # Native links are keyboard reachable and focus their section headings.
    link = page.get_by_role("link", name="Explore services", exact=True)
    link.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#service-directory")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.locator("#services .service").first).to_be_focused()
    bubble.press("Enter")
    expect(page.get_by_role("dialog", name="Ask Haven")).to_be_visible()
    expect(page.locator("#ask")).to_be_focused()
    page.keyboard.press("Escape")
    expect(bubble).to_be_focused()
    expect(page.get_by_role("link", name="Read the service guide", exact=True)).to_have_attribute("href","/guide")


def verify_haven(page, resident, url):
    log = page.locator("#haven-log")
    def ask(text):
        page.locator("#ask").fill(text)
        page.locator("#ask").press("Enter")
    def choose(label):
        page.locator("#haven-actions").get_by_role("button", name=label, exact=True).click()

    bubble = page.get_by_role("button", name="Ask Haven", exact=True)
    bubble.click()
    ask("How do I report a blocked storm drain?")
    expect(log).to_contain_text("Water and drainage")
    expect(log.locator("a")).to_have_attribute("href", "/guide#water")
    source = resident.new_page()
    source.goto(url+"/guide#water")
    expect(source.locator("#water")).to_contain_text("fictional intersection")
    source.get_by_role("link", name="Ask Haven").click()
    expect(source.locator("#haven-panel")).to_be_visible()
    source.close()
    page.locator("#ask").fill("Unsent question")
    page.get_by_role("button", name="Close Haven").click()
    page.locator("nav [data-view=track]").click()
    bubble.click()
    expect(page.locator("#ask")).to_have_value("Unsent question")
    expect(log.locator("a")).to_have_attribute("href", "/guide#water")
    ask("What is the moon made of?")
    expect(log).to_contain_text("narrow that down")
    page.locator("#haven-clear").click()
    expect(log).not_to_contain_text("storm drain")
    ask("My recycling hasn't been collected")
    choose("Missed collection")
    expect(log).to_contain_text("Collection: Recycling")
    expect(log).not_to_contain_text("Which collection was missed")
    choose("Change collection")
    choose("Garbage")
    expect(log).to_contain_text("Collection: Garbage")
    choose("Change collection")
    choose("Recycling")
    # Pause an assisted report mid-location, recover a failed guide lookup,
    # then resume without losing the unsent location or corrected material.
    page.locator("#ask").fill("Demo Library block")
    # Checking an older case must not clear the current Haven draft.
    page.locator("#haven-track").click()
    expect(page.locator("#reference")).to_be_focused()
    page.locator("#reference").fill("Example_1234567890A")
    page.locator("#clear-reference").click()
    expect(page.locator("#reference")).to_have_value("")
    bubble.click()
    expect(page.locator("#ask")).to_have_value("Demo Library block")
    expect(log).not_to_contain_text("Example_1234567890A")
    expect(log).to_contain_text("Your unfinished request is still here")
    choose("Ask a guide question")
    expect(log).to_contain_text("Your request is paused")
    page.route("**/api/haven", lambda route: route.abort())
    ask("What day do they take the bins out?")
    expect(log).to_contain_text("Retry the question")
    expect(page.locator("#ask")).to_have_value("What day do they take the bins out?")
    page.unroute("**/api/haven")
    page.locator("#ask").press("Enter")
    expect(log).to_contain_text("no actual collection dates")
    expect(log.locator("a").last).to_have_attribute("href", "/guide#waste")
    choose("Return to my request")
    expect(page.locator("#ask")).to_have_value("Demo Library block")
    page.locator("#ask").press("Enter")
    expect(log).to_contain_text("Nothing has been sent")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    choose("Review request")
    expect(page.locator("#category")).to_have_value("waste")
    expect(page.locator("#issue-type")).to_have_value("missed_pickup")
    expect(page.locator("#incident-location")).to_have_value("Demo Library block")
    expect(page.locator("#description")).to_have_value("My recycling hasn't been collected")
    expect(page.locator("#request-result")).to_contain_text("Draft from Haven")
    bubble.click()
    page.keyboard.press("Escape")
    expect(page.locator("#incident-location")).to_have_value("Demo Library block")
    page.get_by_role("button", name="Services", exact=True).click()
    page.get_by_role("button", name=re.compile("Roads & sidewalks")).click()
    expect(page.locator("#category")).to_have_value("waste")
    expect(page.locator("#incident-location")).to_have_value("Demo Library block")
    page.get_by_role("button", name="Services", exact=True).click()
    bubble.click()
    ask("A broken swing at the playground")
    choose("Damaged playground")
    ask("Fictional park")
    choose("Review request")
    choose("Return to existing request")
    expect(page.locator("#description")).to_have_value("My recycling hasn't been collected")
    expect(page.locator("#incident-location")).to_have_value("Demo Library block")
    page.get_by_role("button", name="Services", exact=True).click()
    bubble.click()
    page.locator("#haven-clear").click()
    code = "Example_1234567890A"
    lookups = []
    def record_lookup(request):
        if request.url.endswith("/api/haven"):
            lookups.append(request.post_data)
    page.on("request", record_lookup)
    ask("Can you check " + code + "?")
    expect(page.locator("#haven-status")).to_contain_text("private reference")
    expect(log).not_to_contain_text(code)
    expect(page.locator("#ask")).to_have_value("")
    ask("How do I check what happened to my report?")
    expect(log.locator("a")).to_have_attribute("href", "/guide#tracking")
    assert len(lookups) == 1 and code not in lookups[0]
    page.remove_listener("request", record_lookup)
    choose("Open private tracking")
    expect(page.locator("#reference")).to_be_focused()
    page.get_by_role("button", name="Services", exact=True).click()
    page.reload()
    expect(page.locator("#services .service")).to_have_count(6)


def exercise(browser, url):
    resident = browser.new_context(viewport={"width": 375, "height": 812},
                                   is_mobile=True, has_touch=True)
    page = resident.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    check_home_order(page)
    for department in ("roads", "waste", "parks", "water", "permits", "general"):
        photo = page.locator(f'#services img[data-service="{department}"]')
        expect(photo).to_have_attribute("alt", "")
        photo.scroll_into_view_if_needed()
        photo.evaluate("image => image.decode()")
        assert photo.evaluate("image => image.naturalWidth > 0")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name=re.compile("Parks & recreation")).press("Enter")
    expect(page.locator("#category")).to_have_value("parks")
    page.get_by_role("button", name="Services", exact=True).click()
    verify_haven(page, resident, url)
    page.get_by_role("button", name="Submit a service request", exact=False).click()
    page.locator("#category").select_option("waste")
    page.locator("#issue-type").select_option("missed_pickup")
    page.locator("#description").fill("Fictional missed recycling at Demo Library")
    page.locator("#submit-request").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#incident-location")).to_be_focused()
    expect(page.locator("#incident-location")).to_have_attribute("aria-invalid", "true")
    page.locator("#incident-location").fill("Demo Library block")

    # A direct resident can change departments without losing earlier details.
    page.locator("#category").select_option("parks")
    expect(page.locator("#issue-type")).to_have_value("")
    expect(page.locator("#incident-location")).to_have_value("")
    expect(page.locator("#department-draft-status")).to_contain_text("will not be sent")
    page.locator("#issue-type").select_option(label="Damaged playground")
    page.locator("#incident-location").fill("Fictional Park")
    page.locator("#category").select_option("waste")
    expect(page.locator("#issue-type")).to_have_value("missed_pickup")
    expect(page.locator("#incident-location")).to_have_value("Demo Library block")
    expect(page.locator("#department-draft-status")).to_contain_text("Restored")
    page.locator("#category").select_option("parks")
    expect(page.locator("#incident-location")).to_have_value("Fictional Park")
    page.locator("#category").select_option("waste")
    expect(page.locator("#description")).to_have_value("Fictional missed recycling at Demo Library")

    # The first attempt never reaches the server; the second saves but its
    # response is lost; the unchanged third attempt must recover that receipt.
    attempts, keys, saved = [], [], []
    def interrupt(route):
        if route.request.method != "POST":
            route.continue_()
            return
        attempts.append(route.request.post_data_json)
        keys.append(route.request.headers.get("idempotency-key"))
        if len(attempts) == 1:
            route.abort()
        elif len(attempts) == 2:
            response = route.fetch()
            assert response.status == 201
            saved.append(response.json()["id"])
            route.abort()
        else:
            route.continue_()
    page.route(re.compile(r"/api/requests$"), interrupt)
    for _ in range(2):
        page.locator("#submit-request").click()
        expect(page.locator("#request-result")).to_contain_text("Your details are still here.")
        expect(page.locator("#description")).to_have_value("Fictional missed recycling at Demo Library")
        expect(page.locator("#incident-location")).to_have_value("Demo Library block")
    page.locator("#submit-request").click()
    expect(page.locator("#request-result")).to_contain_text("Keep your tracking reference private")
    expect(page.locator("#reference")).to_have_value(saved[0])
    assert len(attempts) == 3 and attempts[0] == attempts[1] == attempts[2]
    assert keys[0] and len(set(keys)) == 1
    assert attempts[0]["incident_location"] == "Demo Library block"
    expect(page.locator("#department-draft-status")).to_be_empty()
    page.locator("#category").select_option("parks")
    expect(page.locator("#incident-location")).to_have_value("")
    page.locator("#category").select_option("waste")
    page.get_by_role("button", name="Track this request").click()
    page.get_by_role("button", name="Find request").click()
    expect(page.locator("#track-result")).to_contain_text("Submitted")
    # An independent staff browser sees exactly one case; a valid staff
    # mutation uses the same browser-origin security checks as administrators.
    staff = browser.new_context()
    work = staff.new_page()
    work.on("pageerror", lambda error: errors.append(str(error)))
    work.goto(url)
    work.locator("[data-view=admin]").click()
    work.locator("#username").fill("waste-clerk")
    work.locator("#password").fill("fictional-staff-test")
    work.locator("#login-form button").click()
    expect(work.locator("#account-scope")).to_contain_text("Service staff")
    row = work.locator("#admin-requests tbody tr").filter(has_text="Fictional missed recycling at Demo Library")
    expect(row).to_have_count(1)
    expect(work.locator("#notice-admin")).to_be_hidden()
    expect(work.locator("#site-checks")).to_be_hidden()
    row.get_by_role("button", name="Claim request:", exact=False).click()
    expect(row).to_contain_text("waste-clerk")
    row.get_by_role("combobox", name="Update request status:", exact=False).select_option("In progress")
    expect(work.locator("#queue-result")).to_contain_text("Request updated")
    page.get_by_role("button", name="Find request").click()
    expect(page.locator("#track-result")).to_contain_text("In progress")
    page.locator("#clear-reference").click()
    expect(page.locator("#reference")).to_have_value("")
    expect(page.locator("#track-result")).to_be_empty()

    # Admin publishes, corrects and restores a fictional notice.
    work.locator("#logout").click()
    work.locator("#username").fill("admin")
    work.locator("#password").fill("fictional-admin-test")
    work.locator("#login-form button").click()
    checks = work.locator("#site-checks-content")
    expect(checks.locator("tbody tr")).to_have_count(14)
    expect(checks.locator("tbody tr").filter(has=work.get_by_role("cell", name="ok", exact=True))).to_have_count(14)
    editor = work.locator("#notice-editor")
    expect(editor.get_by_role("button", name="Save draft and preview")).to_be_visible()
    editor.get_by_label("Title", exact=True).fill("Fictional collection delay")
    editor.get_by_label("Message", exact=True).fill("Collection resumes tomorrow.")
    editor.get_by_role("button", name="Save draft and preview").click()
    expect(editor.get_by_role("button", name="Publish saved draft")).to_be_enabled()
    # A resident cannot see an unpublished draft.
    page.reload()
    expect(page.locator("#services .service")).to_have_count(6)
    expect(page.locator("#public-notice")).to_be_hidden()
    assert page.request.get(url + "/api/notice").json() is None
    editor.get_by_role("button", name="Publish saved draft").click()
    expect(editor.get_by_role("button", name="Withdraw notice")).to_be_visible()
    page.reload()
    expect(page.locator("#notice-content")).to_contain_text("Fictional collection delay")
    check_home_order(page, notice=True)
    editor.get_by_label("Title", exact=True).fill("Fictional schedule correction")
    expect(editor.get_by_role("button", name="Publish saved draft")).to_be_disabled()
    editor.get_by_role("button", name="Save draft and preview").click()
    expect(editor.get_by_role("button", name="Publish saved draft")).to_be_enabled()
    editor.get_by_role("button", name="Publish saved draft").click()
    restore = editor.get_by_role("button", name="Restore Fictional collection delay")
    expect(restore).to_be_visible()
    page.reload()
    expect(page.locator("#notice-content")).to_contain_text("Fictional schedule correction")
    restore.click()
    expect(editor.get_by_role("button", name="Restore Fictional schedule correction")).to_be_visible()
    page.reload()
    expect(page.locator("#notice-content")).to_contain_text("Fictional collection delay")
    work.locator("#logout").click()
    expect(editor).to_be_empty()
    expect(checks).to_be_empty()
    expect(work.locator("#dashboard")).to_be_hidden()
    assert not errors, errors
    staff.close()
    resident.close()
    print("Browser smoke passed: mobile validation, before/after-save loss, one receipt, staff claim and status, privacy clear, notice preview/publish/rollback, logout.")


def main():
    with tempfile.TemporaryDirectory() as directory:
        env = dict(os.environ, CIVIC_DB=str(Path(directory) / "browser.db"),
                   CIVIC_ADMIN_PASSWORD="fictional-admin-test",
                   CIVIC_STAFF_ACCOUNTS=json.dumps({"waste-clerk":{"password":"fictional-staff-test","department":"waste"}}),
                   CIVIC_SECURE_COOKIE="0", CIVIC_PUBLIC_ORIGIN="")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1",
                                   "--port", str(port)], cwd=ROOT, env=env)
        try:
            deadline = time.monotonic() + 30
            while True:
                if server.poll() is not None:
                    raise RuntimeError("Demo server exited")
                try:
                    with urlopen(url + "/api/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    if time.monotonic() > deadline:
                        raise RuntimeError("Demo server did not start")
                    time.sleep(0.2)
            # Check the actual running app, not only the HTTP test fixture.
            subprocess.run([sys.executable, "site_probe.py", "--origin", url, "--db", env["CIVIC_DB"]],
                           cwd=ROOT, check=True)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                try:
                    exercise(browser, url)
                finally:
                    browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
