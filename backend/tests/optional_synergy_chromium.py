"""Loopback browser driver for the actual signed optional provider test."""

import json
import sys

from playwright.sync_api import sync_playwright

case = json.loads(sys.stdin.readline())
base = case["url"]
workspace = f"{base}/workspaces/{case['workspace']}"
route = f"{base}/api/workspaces/{case['workspace']}/features/synergy"


def control(step):
    """Synchronize the screen check with an isolated worker pass."""
    print(step, flush=True)
    return json.loads(sys.stdin.readline())


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=case["chromium"],
        headless=True,
        args=["--disable-dev-shm-usage", "--disable-gpu"],
    )
    anonymous = pw.request.new_context()
    assert anonymous.get(route).status in (401, 403)
    assert anonymous.get(f"{base}/api/chat/threads/{case['thread']}").status in (
        401,
        403,
        404,
    )
    anonymous.dispose()
    context = browser.new_context(viewport={"width": 1360, "height": 898})
    context.route(
        "**/*",
        lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort(),
    )
    page = context.new_page()
    page.set_default_timeout(20000)
    page.goto(base + "/login", wait_until="domcontentloaded")
    page.locator('input[type="email"]').first.fill(case["email"])
    page.locator('input[type="password"]').first.fill(case["password"])
    page.locator('input[type="password"]').first.press("Enter")
    page.wait_for_url(lambda u: "/login" not in u, timeout=25000)
    page.goto(workspace, wait_until="domcontentloaded")
    page.get_by_text("Synthetic optional", exact=True).first.wait_for()
    app = page.locator('a[href^="/apps/n.WorkspaceApp."]').first
    app.wait_for()
    close = page.get_by_role("button", name="Close chat", exact=True)
    if close.count() and close.first.is_visible():
        close.first.click()
    page.get_by_role("button", name="Settings", exact=True).first.click()
    page.get_by_role("button", name="Synergy", exact=True).first.click()
    enable = page.get_by_role("checkbox", name="Enable Synergy", exact=True)
    enable.wait_for()
    catalog = (
        page.get_by_text("DeepSeek V4.1 Flash on Ollama Cloud", exact=False).count() > 0
    )
    assert catalog == (case["purpose"] == "public-terms")
    workshop = case["purpose"] == "workshop.v1"
    if workshop:
        assert enable.is_checked()
        assert page.get_by_role("checkbox", name="Allow this operation").is_checked()
        page.get_by_role("checkbox", name="Dry run only").uncheck()
    else:
        assert not enable.is_checked()
        assert page.get_by_label("Operation", exact=True).count() == 0
        enable.check()
    for name in (
        "Read requests",
        "Read offers" if workshop else "Read loans",
        "Show permitted suggestions in the Field",
        "Notify me in Inbox",
        "Chat · Dispatch review",
    ):
        page.get_by_role("checkbox", name=name, exact=True).check()
    page.get_by_role("button", name="Save Synergy", exact=True).click()
    page.get_by_text("Saved. Observation enabled.", exact=True).wait_for()
    page.keyboard.press("Escape")
    assert control("enabled") is True
    field = page.get_by_role("region", name="Synergy Field")
    assert field.count() == 0
    app_url = base + app.get_attribute("href")
    app.click()
    page.wait_for_url(app_url)
    field.get_by_role("group", name="Suggested connections").wait_for()
    assert page.locator('a[href$="section=home"][aria-current="page"]').count() == 1
    assert page.get_by_role("link", name="Field", exact=True).count() == 0
    view_list = field.get_by_role("button", name="List", exact=True)
    view_list.focus()
    page.keyboard.press("Enter")
    show = field.get_by_role("button", name="Show on map")
    show.first.click()
    field.locator(".sf-match:focus").wait_for()
    if workshop:
        view_list.click()
        page.set_viewport_size({"width": 390, "height": 844})
        hold = field.get_by_role("button", name="Hold offer")
        hold.first.wait_for()
        assert hold.count() == 2
        assert field.get_by_text("Offer · 3 h available").count() == 2
        assert field.get_by_text("Request · HTML mentor · 2 h").count() == 1
        assert field.get_by_role("link", name="Open in Chat").count() == 2
        hold.first.focus()
        page.keyboard.press("Enter")
        field.get_by_role("button", name="Release hold").wait_for()
        assert hold.count() == 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.reload()
        view_list.click()
        field.get_by_role("button", name="Release hold").wait_for()
        print("verified", flush=True)
        browser.close()
        sys.exit(0)
    field.get_by_text("Loan · 3 available").wait_for()
    if catalog:
        rationale = field.locator("summary").filter(has_text="Why this suggestion?")
        rationale.focus()
        page.keyboard.press("Enter")
        field.get_by_text("DeepSeek suggested", exact=False).wait_for()
        assert "barcode scanner" in field.inner_text()
        assert "reader stand" not in field.inner_text()
    assert field.get_by_role("link").count() == 3
    jump = field.get_by_role("link", name="Open in Chat")
    assert jump.get_attribute("href") == f"/agent?thread={case['thread']}"
    page.set_viewport_size({"width": 390, "height": 844})
    jump.scroll_into_view_if_needed()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert jump.bounding_box()["height"] >= 44
    # A failed refresh evicts both evidence and the thread link. Recovery must
    # read the current server projection without a manual reload or new notice.
    page.route(route, lambda r: r.fulfill(status=503, json={}), times=1)
    page.get_by_text("Synergy is temporarily unavailable. Retrying…").wait_for()
    assert field.count() == 0 and jump.count() == 0
    jump.wait_for()
    jump.focus()
    page.keyboard.press("Enter")
    page.wait_for_url(f"{base}/agent?thread={case['thread']}")
    page.get_by_role("button", name="Review offer").wait_for()
    assert page.get_by_role("region", name="App notice").count() == 1
    page.get_by_role("button", name="Review offer").click()
    page.get_by_text("Private loan", exact=True).first.wait_for()
    page.go_back()
    page.get_by_role("button", name="Review offer").wait_for()
    page.go_back()
    jump.wait_for()
    assert page.url == app_url
    # Permission loss must clear evidence and stop polling rather than retry.
    blocked = []

    def denied(request):
        """Count refreshes while the workspace grants are unavailable."""
        blocked.append(True)
        request.fulfill(status=403, json={})

    page.route(route, denied)
    field.wait_for(state="detached")
    page.wait_for_timeout(4600)
    assert blocked == [True]
    assert field.count() == 0 and jump.count() == 0
    print("verified", flush=True)
    browser.close()
