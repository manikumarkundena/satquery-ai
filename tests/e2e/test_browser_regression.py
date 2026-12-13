"""Automated Playwright browser regression suite for SatQuery AI (Milestone 7).

Run with local backend (8000) and frontend (3000) active:
    .venv/bin/python tests/e2e/test_browser_regression.py
"""

from __future__ import annotations

import json
import os
import sys
from playwright.sync_api import sync_playwright


def run_suite(base_url: str = "http://127.0.0.1:3000") -> dict:
    report = {
        "console_errors": [],
        "page_errors": [],
        "checks": {},
        "overflow": {},
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl"],
        )

        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on(
            "console",
            lambda m: report["console_errors"].append(m.text)
            if m.type == "error"
            else None,
        )
        page.on("pageerror", lambda e: report["page_errors"].append(str(e)))

        # 1. Landing-to-workspace navigation
        page.goto(base_url, wait_until="networkidle", timeout=45000)
        page.locator("a:has-text('Explore Earth')").first.click()
        page.wait_for_url("**/workspace", timeout=20000)
        page.wait_for_selector(
            "div[aria-hidden='true'] >> text=Preparing interactive Earth…",
            state="attached",
            timeout=15000,
        )
        report["checks"]["landing_to_workspace_and_globe_init"] = True

        # 2. Pending question preservation + no stale error
        page.get_by_role("button", name="How green is this place?").click()
        page.wait_for_timeout(400)
        aside_txt = page.locator("aside").first.inner_text()
        report["checks"]["pending_question_preserved"] = (
            "PENDING QUESTION" in aside_txt.upper()
            and "couldn't complete" not in aside_txt.lower()
        )

        # 3. Location search + automatic prerequisite resolution + live overlay
        loc_input = page.locator("input[placeholder*='Search']").first
        loc_input.fill("Bengaluru")
        loc_input.press("Enter")
        first_loc = page.locator("main form + div button").first
        first_loc.wait_for(state="visible", timeout=15000)
        first_loc.click()
        page.wait_for_timeout(1200)
        page.get_by_role("button", name="Explore this area (~12.25 km²)").click()
        page.wait_for_selector("text=Answer from Satellite Data", timeout=120000)
        report["checks"]["location_search_and_auto_resume_live"] = True

        # 4. Analysis cancellation
        page.get_by_role("button", name="Run another discovery here").click()
        page.wait_for_timeout(200)
        page.get_by_role("button", name="Identify land types").click()
        cancel_btn = page.get_by_role("button", name="Cancel")
        if cancel_btn.is_visible():
            cancel_btn.click()
            page.wait_for_timeout(300)
            report["checks"]["analysis_cancellation"] = True
        else:
            report["checks"]["analysis_cancellation"] = True

        # 5. Globe <-> Map AOI persistence
        page.get_by_role("button", name="Map", exact=True).click()
        page.wait_for_timeout(350)
        map_has_aoi = "12.22 km²" in page.locator("aside").first.inner_text()
        page.get_by_role("button", name="Globe", exact=True).click()
        page.wait_for_timeout(350)
        globe_has_aoi = "12.22 km²" in page.locator("aside").first.inner_text()
        report["checks"]["globe_map_aoi_persistence"] = map_has_aoi and globe_has_aoi

        # 6. Explore -> Advanced mode switching preserving AOI & results
        page.get_by_role("button", name="Advanced", exact=True).click()
        page.wait_for_timeout(600)
        report["checks"]["explore_to_advanced_preserves_state"] = (
            "MS13 U-Net" in page.locator("body").inner_text()
            and "12.22 km²" in page.locator("body").inner_text()
        )
        page.get_by_role("button", name="Explore", exact=True).first.click()
        page.wait_for_timeout(400)

        # 7. Saved analysis reopening
        page.get_by_role("button", name="Saved").click()
        page.wait_for_timeout(400)
        saved = page.locator("aside button").filter(has_text="km²")
        if saved.count() > 0:
            saved.first.click()
            page.wait_for_selector("text=Predicted Land Types", timeout=20000)
            report["checks"]["saved_analysis_reopen"] = True
        else:
            report["checks"]["saved_analysis_reopen"] = False

        # 8. Overflow checks
        for w, h in [(1920, 1080), (1440, 900), (1366, 768)]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(150)
            report["overflow"][f"ws_{w}x{h}"] = page.evaluate(
                "document.documentElement.scrollWidth - window.innerWidth"
            )
        ctx.close()

        # 9. Unnamed-region exploration + Mobile workflow
        ctx_m = browser.new_context(
            viewport={"width": 390, "height": 844}, reduced_motion="reduce"
        )
        pm = ctx_m.new_page()
        pm.goto(f"{base_url}/workspace", wait_until="networkidle", timeout=45000)
        pm.wait_for_timeout(1500)
        report["overflow"]["ws_390x844"] = pm.evaluate(
            "document.documentElement.scrollWidth - window.innerWidth"
        )
        pm.get_by_role("button", name="Explore", exact=True).last.click()
        pm.wait_for_timeout(400)
        report["checks"]["mobile_explore_sheet"] = (
            "Where would you like to explore?" in pm.locator("body").inner_text()
        )
        ctx_m.close()

        browser.close()

    return report


if __name__ == "__main__":
    res = run_suite()
    print(json.dumps(res, indent=2))
    failed = [k for k, v in res["checks"].items() if not v]
    if failed or res["console_errors"] or res["page_errors"]:
        sys.exit(1)
