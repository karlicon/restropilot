"""Run against a running application with python tests/browser_smoke.py."""

import os
import shutil
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

URL = os.getenv("DINEPILOT_TEST_URL", "http://127.0.0.1:3000").rstrip("/")

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(
        executable_path=os.getenv("CHROMIUM_BIN") or shutil.which("chromium"),
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    desktop = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = desktop.new_page()
    page.goto(URL)
    expect(
        page.get_by_role(
            "heading",
            name="Turn your existing restaurant cameras into an AI-powered management system.",
        )
    ).to_be_visible()
    page.get_by_role("button", name="Simulate arrival").click()
    expect(page.get_by_role("button", name="Simulate departure")).to_be_visible()
    page.get_by_role("link", name="Try interactive demo").click()
    expect(page.get_by_role("heading", name="Operations overview")).to_be_visible(
        timeout=20000
    )
    expect(page.get_by_role("heading", name="Live floor plan")).to_be_visible(
        timeout=20000
    )
    expect(page.get_by_text("Live", exact=True)).to_be_visible(timeout=15000)
    expect(page.locator(".floor-table")).to_have_count(20)
    screenshot_dir = os.getenv("DINEPILOT_SCREENSHOTS")
    if screenshot_dir:
        page.screenshot(path=screenshot_dir + "/desktop.png", full_page=True)
    page.get_by_role("button", name="T02 · Available").click()
    expect(page.get_by_role("dialog", name="Table T02")).to_be_visible()
    page.get_by_role("button", name="Seat party").click()
    expect(page.get_by_role("button", name="Record departure")).to_be_visible()
    page.get_by_role("button", name="Record departure").click()
    expect(page.get_by_role("button", name="Confirm clean and ready")).to_be_visible()
    page.get_by_role("button", name="Confirm clean and ready").click()
    expect(page.get_by_role("button", name="Seat party")).to_be_visible()
    page.get_by_role("button", name="Close", exact=True).click()
    page.get_by_role("button", name="Edit layout").click()
    table = page.get_by_role("button", name="T02 · Available")
    before = table.get_attribute("style")
    bounds = table.bounding_box()
    page.mouse.move(
        bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
    )
    page.mouse.down()
    page.mouse.move(
        bounds["x"] + bounds["width"] / 2 + 15,
        bounds["y"] + bounds["height"] / 2 + 12,
        steps=5,
    )
    page.mouse.up()
    expect(page.get_by_role("status").filter(has_text="Saved")).to_be_visible()
    assert table.get_attribute("style") != before
    page.get_by_role("button", name="Waiting list", exact=True).click()
    page.get_by_role("button", name="QR link").click()
    guest_url = page.get_by_role("textbox", name="Guest waitlist URL").input_value()
    guest = browser.new_context(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    ).new_page()
    guest.goto(guest_url)
    guest.get_by_label("Name or nickname").fill("Browser guest")
    guest.get_by_role("button", name="Join waiting list").click()
    expect(guest.get_by_text("You’re on the waiting list.")).to_be_visible()
    page.get_by_role("button", name="Close", exact=True).click()
    expect(page.get_by_text("Browser guest")).to_be_visible(timeout=15000)
    guest.get_by_role("button", name="Cancel waiting").click()
    expect(guest.get_by_text("Your ticket has been cancelled.")).to_be_visible()
    expect(page.get_by_text("Browser guest")).not_to_be_visible(timeout=15000)

    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_label("Checkout plan").select_option("professional")
    page.get_by_role("button", name="Start sandbox checkout").click()
    page.get_by_role("button", name="Confirm test subscription").click()
    expect(page.get_by_text("Current plan", exact=False)).to_contain_text(
        "sandbox active"
    )
    page.get_by_role("button", name="Cancel test subscription").click()
    expect(page.get_by_role("button", name="Start sandbox checkout")).to_be_visible()
    phone = browser.new_context(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    ).new_page()
    phone.goto(URL + "/demo")
    expect(phone.locator(".floor-table")).to_have_count(20, timeout=20000)
    assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    if screenshot_dir:
        phone.screenshot(path=screenshot_dir + "/mobile.png", full_page=True)
    phone.get_by_role("button", name="Open navigation").click()
    phone.get_by_role("button", name="Staff tasks", exact=True).click()
    expect(phone.get_by_role("heading", name="Branch tasks")).to_be_visible()
    phone.get_by_role("button", name="Accept", exact=True).first.click()
    expect(phone.get_by_text("in progress", exact=False).first).to_be_visible()

    tablet = browser.new_context(viewport={"width": 834, "height": 1112}).new_page()
    tablet.goto(URL + "/demo")
    expect(tablet.locator(".floor-table")).to_have_count(20)
    assert tablet.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    tablet.get_by_label("Preview demo role").select_option("cleaner")
    expect(tablet.get_by_label("Preview demo role")).to_have_value("cleaner")
    expect(tablet.get_by_role("heading", name="My tasks")).to_be_visible()
    tablet.get_by_label("Preview demo role").select_option("owner")
    expect(tablet.get_by_label("Preview demo role")).to_have_value("owner")

    booking = browser.new_context().new_page()
    booking.goto(URL)
    booking.get_by_role("button", name="Book a demo").click()
    booking.get_by_label("Restaurant name").fill("Demo request from browser test")
    booking.get_by_label("Work email").fill("booking@example.test")
    booking.get_by_role("button", name="Request demo").click()
    expect(booking.get_by_text("Demo request saved.", exact=False)).to_be_visible()

    account = browser.new_context().new_page()
    account.goto(URL + "/login?mode=register")
    account.get_by_label("Name", exact=True).fill("Browser owner")
    account.get_by_label("Email").fill("browser-" + uuid4().hex + "@example.test")
    account.get_by_label("Password").fill("browser-demo-test-78")
    account.get_by_role("button", name="Create account").click()
    account.get_by_label("Restaurant name").fill("Browser test restaurant")
    account.get_by_label("First branch").fill("Central")
    account.get_by_role("button", name="Create workspace").click()
    expect(account.get_by_role("heading", name="Live floor plan")).to_be_visible()
    account.get_by_role("button", name="Add table").click()
    account.get_by_label("Table number").fill("A01")
    account.get_by_role("button", name="Save", exact=True).click()
    expect(account.get_by_role("button", name="A01 · Available")).to_be_visible()
    assert account.get_by_text("Demo mode", exact=True).count() == 0
    account.get_by_role("button", name="Settings", exact=True).click()
    expect(
        account.get_by_role("heading", name="Management report delivery")
    ).to_be_visible()
    if account.get_by_text(
        "Preview mode records scheduled deliveries locally."
    ).is_visible():
        account.get_by_label("Email reports to my account").check()
        account.get_by_role("button", name="Save delivery preferences").click()
        expect(
            account.get_by_text("Report delivery preferences saved.")
        ).to_be_visible()
    account.get_by_role("button", name="Waiting list", exact=True).click()
    account.get_by_role("button", name="QR link").click()
    account.get_by_label("QR destination").select_option("restaurant")
    restaurant_queue = browser.new_context().new_page()
    restaurant_queue.goto(account.get_by_label("Guest waitlist URL").input_value())
    restaurant_queue.get_by_role("link", name="Central").click()
    expect(
        restaurant_queue.get_by_role("button", name="Join waiting list")
    ).to_be_visible()
    browser.close()
    print(
        "Desktop, tablet, mobile, WebSocket, guest QR, demo roles, demo request and onboarding checks passed."
    )
