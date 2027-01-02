"""Drive the real local UI. Only fictional accounts cross this process pipe."""

import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

case = json.loads(input())
base = case["url"]
folder = Path(case["folder"])
loan = f"Loan · {case['units']} available"
ws = base + "/workspaces/" + case["workspace"]


def control(step):
    """Request one sanctioned fixture change and await confirmation."""
    print(step, flush=True)
    return json.loads(input())


def shot(page, name):
    """Capture a synthetic page after real browser interaction."""
    page.screenshot(path=folder / (name + ".png"), animations="disabled")


def launch(browser, account, width, height, theme="light"):
    """Authenticate through Core in an isolated browser session."""
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        color_scheme=theme,
        reduced_motion="reduce",
    )
    ctx.route(
        "**/*",
        lambda route: (
            route.continue_()
            if route.request.url.startswith(base + "/")
            or route.request.url.startswith("data:")
            else route.abort()
        ),
    )
    ctx.add_init_script("localStorage.setItem('t75_theme'," + json.dumps(theme) + ")")
    page = ctx.new_page()
    page.set_default_timeout(16000)
    page.on(
        "pageerror",
        lambda e: print("js error", str(e).splitlines()[0][:90], flush=True),
    )
    page.on(
        "response",
        lambda r: (
            print("http", r.status, r.url.split("?")[0].split("/")[-1][:36], flush=True)
            if r.status >= 400
            else None
        ),
    )
    page.goto(base + "/login", wait_until="domcontentloaded")
    page.locator('input[type="email"]').first.fill(case[account][0])
    page.locator('input[type="password"]').first.fill(case[account][1])
    page.locator('input[type="password"]').first.press("Enter")
    page.wait_for_url(lambda u: "/login" not in u, timeout=22000)
    page.goto(ws, wait_until="domcontentloaded")
    page.get_by_text("Private operations", exact=True).first.wait_for()
    page.wait_for_timeout(840)
    close = page.get_by_role("button", name="Close chat", exact=True)
    if close.count() and close.first.is_visible():
        close.first.click()
        page.wait_for_timeout(360)
    print("login", account, "ok", flush=True)
    return page


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=case["browser"], headless=True, args=["--disable-dev-shm-usage"]
    )
    owner = launch(browser, "owner", 1360, 898)

    def button(s):
        """Find an exact native button."""
        return owner.get_by_role("button", name=s, exact=True).first

    def check(s):
        """Find an accessible grant toggle."""
        return owner.get_by_role("checkbox", name=s, exact=True)

    def settings():
        """Open the workspace feature through its existing settings."""
        if owner.url != ws:
            owner.goto(ws)
            owner.get_by_text("Private operations", exact=True).first.wait_for()
        button("Settings").click()
        button("Synergy").click()
        check("Enable Synergy").wait_for()

    def operation(label):
        """Choose the approved local test operation."""
        owner.get_by_label("Operation", exact=True).click()
        owner.get_by_role("option", name=label, exact=True).click()
        check("Allow this operation").check()
        check("Dry run only").uncheck()

    def save(off=False):
        """Wait for server confirmation before dismissing settings."""
        button("Save Synergy").click()
        owner.get_by_text(
            "Saved. Observation is off." if off else "Saved. Observation enabled.",
            exact=True,
        ).wait_for()
        owner.keyboard.press("Escape")
        button("Save Synergy").wait_for(state="hidden")

    def field(p):
        """Read only the visible workspace projection."""
        return p.get_by_role("region", name="Synergy Field")

    def open_field(p):
        """The workspace overview links to the app and never embeds the Field."""
        assert field(p).count() == 0
        p.locator('a[href^="/apps/"]').filter(has_text="Dispatch fixture").first.click()
        p.get_by_role("heading", name="Field", exact=True).wait_for()

    def found(p):
        """Check resource links and private action state."""
        field(p).get_by_text("Flagged for private review").wait_for()
        assert field(p).get_by_role("link").count() == (3 if case["thread"] else 2)
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")

    shot(owner, "home")
    settings()
    assert not check("Enable Synergy").is_checked()
    check("Enable Synergy").check()
    assert button("Save Synergy").is_disabled()
    for name in (
        "Read requests",
        "Read loans",
        "Show permitted suggestions in the Field",
        "Notify me in Inbox",
    ):
        check(name).check()
    if case["thread"]:
        check("Chat · Dispatch review").check()
    shot(owner, "scope")
    operation("Flag for private review")
    shot(owner, "grants")
    save()
    control("enabled")
    open_field(owner)
    found(owner)
    field(owner).get_by_text(loan).wait_for()
    shot(owner, "discovery")
    owner.reload()
    found(owner)
    settings()
    assert (
        check("Enable Synergy").is_checked()
        and check("Allow this operation").is_checked()
    )
    shot(owner, "persisted")
    owner.keyboard.press("Escape")
    member = launch(browser, "member", 390, 844, "dark")
    open_field(member)
    field(member).scroll_into_view_if_needed()
    field(member).get_by_text(loan).click(trial=True)
    shot(member, "reader")
    field(member).get_by_text(loan).wait_for()
    assert field(member).get_by_role("link").count() == 2
    assert field(member).get_by_text("Flagged for private review").count() == 0
    assert member.evaluate("document.documentElement.scrollWidth <= innerWidth")
    field(member).get_by_role("link", name=loan).click()
    member.wait_for_url(re.compile(r".*[?&]entry=.*"))
    member.wait_for_timeout(1550)
    shot(member, "source")
    member.get_by_text("Private loan", exact=True).first.wait_for()
    assert "n.Entry." not in member.locator("body").inner_text()
    member.go_back()
    field(member).get_by_text(loan).wait_for()
    open_field(owner)
    control("restart")
    owner.reload()
    found(owner)
    control("revoke")
    field(member).get_by_text("No suggested connections to show.").wait_for()
    assert field(member).get_by_role("link").count() == 0
    shot(member, "restricted")
    # The workspace feed and the App share exactly the current projection.
    owner.goto(base + "/feed")
    layouts = owner.get_by_role("group", name="Workspace feed layout")
    layouts.get_by_role("button", name="Hybrid", exact=True).click()
    side = owner.get_by_role("complementary", name="Synergy Field")
    side.get_by_role("button", name=loan, exact=True).click()
    owner.locator('[data-suggested="selected"]').get_by_text(
        "Private loan", exact=True
    ).first.wait_for()
    assert owner.locator("[data-suggested]").count() == 2
    # In Hybrid the existing dot draws a line only beside the active
    # introduction. This browser context runs with reduced motion.
    owner.wait_for_function(
        """() => {
          const rows = document.querySelectorAll('[data-reading]');
          if (rows.length !== 1 || rows[0].dataset.suggested !== 'selected') return false;
          const dot = rows[0].querySelector('[data-entry-dot]');
          const title = rows[0].querySelector('[data-entry-intro] h3');
          const first = rows[0].querySelector('.entry-meta-grid > :first-child');
          if (!dot || !title || !first) return false;
          const marker = getComputedStyle(dot, '::after');
          const top = dot.getBoundingClientRect().top + parseFloat(marker.top);
          const end = top + parseFloat(marker.height);
          return marker.transitionDuration === '0s'
            && new DOMMatrix(marker.transform).d === 1
            && Math.abs(top - title.getBoundingClientRect().top) < 1
            && Math.abs(end - first.getBoundingClientRect().bottom) < 1
            && end < rows[0].getBoundingClientRect().bottom;
        }"""
    )
    shot(owner, "hybrid")
    layouts.get_by_role("button", name="Field", exact=True).click()
    assert not owner.locator("[data-feed-row]").first.is_visible()
    layouts.get_by_role("button", name="Feed", exact=True).click()
    assert side.count() == 0
    owner.reload()
    layouts.wait_for()
    assert (
        layouts.get_by_role("button", name="Feed", exact=True).get_attribute(
            "aria-pressed"
        )
        == "true"
    )
    member.goto(base + "/feed")
    member.get_by_role("button", name="Field", exact=True).click()
    member.get_by_text("No suggested connections to show.").wait_for()
    assert member.locator("[data-suggested]").count() == 0
    assert not member.get_by_role("link", name="Open in Chat").count()
    owner.goto(ws)
    open_field(owner)
    if case["thread"]:
        target = base + "/agent?thread=" + case["thread"]
        field(owner).get_by_role("link", name="Open in Chat").click()
        owner.wait_for_url(target)
        owner.get_by_role("button", name="Review offer").wait_for()
        assert owner.get_by_role("region", name="App notice").count() == 1
        shot(owner, "chat")
        owner.get_by_role("button", name="Review offer").click()
        owner.get_by_text("Private loan", exact=True).first.wait_for()
        shot(owner, "chat-link")
        owner.goto(target)
        owner.get_by_role("button", name="Review offer").wait_for()
        with member.expect_response(
            lambda r: r.url.split("?")[0].endswith("/chat/threads/" + case["thread"])
        ) as denied:
            member.goto(target)
        assert denied.value.status in (403, 404)
        assert "Dispatch review" not in denied.value.text()
        shot(member, "denied")
        assert "Dispatch review" not in member.locator("body").inner_text()
        assert loan not in member.locator("body").inner_text()
        assert member.get_by_role("button", name="Review offer").count() == 0
        control("correct")
        owner.get_by_text("App notice unavailable").wait_for()
        assert owner.get_by_role("button", name="Review offer").count() == 0
        shot(owner, "withdrawn")
        owner.reload()
        owner.get_by_text("App notice unavailable").wait_for()
        owner.goto(ws)
        open_field(owner)
        field(owner).get_by_text("No suggested connections to show.").wait_for()
        settings()
        check("Chat · Dispatch review").uncheck()
        save()
        control("run")
    else:
        settings()
        operation("Request a reservation review")
        save()
        control("run")
        open_field(owner)
        field(owner).get_by_text("Human approval required", exact=False).wait_for()
        shot(owner, "pending")
        control("correct")
        field(owner).get_by_text("No suggested connections to show.").wait_for()
        shot(owner, "corrected")
    settings()
    control("arm")
    check("Enable Synergy").uncheck()
    save(True)
    control("off")
    open_field(owner)
    owner.get_by_text("The Field is inactive in this workspace.").wait_for()
    field(owner).wait_for(state="hidden")
    with owner.expect_response(lambda r: r.url.endswith("/features/synergy")) as status:
        owner.goto(base + "/feed")
    assert status.value.json() == {"enabled": False}
    owner.get_by_role("heading", name="Feed", exact=True).first.wait_for()
    assert layouts.count() == 0 and side.count() == 0
    browser.close()
