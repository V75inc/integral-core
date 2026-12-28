"""Loopback browser driver for the actual signed optional provider test."""

import json
import sys

from playwright.sync_api import sync_playwright

case = json.loads(sys.stdin.readline())
base = case["url"]
workspace = f"{base}/workspaces/{case['workspace']}"
route = f"{base}/api/workspaces/{case['workspace']}/features/synergy"


def control(step):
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
    close = page.get_by_role("button", name="Close chat", exact=True)
    if close.count() and close.first.is_visible():
        close.first.click()
    page.get_by_role("button", name="Settings", exact=True).first.click()
    page.get_by_role("button", name="Synergy", exact=True).first.click()
    enable = page.get_by_role("checkbox", name="Enable Synergy", exact=True)
    assert not enable.is_checked()
    assert page.get_by_label("Operation", exact=True).count() == 0
    enable.check()
    for name in (
        "Read requests",
        "Read loans",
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
    field.get_by_text("Loan · 3 available").wait_for()
    assert field.get_by_role("link").count() == 2
    page.goto(f"{base}/agent?thread={case['thread']}")
    page.get_by_role("button", name="Review offer").wait_for()
    assert page.get_by_role("region", name="App notice").count() == 1
    page.get_by_role("button", name="Review offer").click()
    page.get_by_text("Private loan", exact=True).first.wait_for()
    print("verified", flush=True)
    browser.close()
