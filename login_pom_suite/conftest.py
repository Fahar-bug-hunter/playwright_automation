from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
import time

import pytest
from playwright.sync_api import Page, sync_playwright

from pages import LoginPage, SecurePage

REPORTS_DIR = Path("reports")
SCREENSHOTS_DIR = REPORTS_DIR / "screenshots"

_SESSION_RECORDS: list[dict] = []
_SESSION_START_TS = 0.0
_SESSION_STARTED_UTC = ""


def _safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "test_case"


@pytest.fixture(scope="session")
def chrome_page():
    global _SESSION_START_TS, _SESSION_STARTED_UTC
    _SESSION_STARTED_UTC = datetime.now(timezone.utc).isoformat()
    _SESSION_START_TS = time.perf_counter()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=150)
        context = browser.new_context()
        page = context.new_page()
        try:
            yield page
        finally:
            context.close()
            browser.close()


@pytest.fixture
def login_page(chrome_page: Page) -> LoginPage:
    return LoginPage(chrome_page)


@pytest.fixture
def secure_page(chrome_page: Page) -> SecurePage:
    return SecurePage(chrome_page)


@pytest.fixture(autouse=True)
def _track_and_screenshot_on_failure(request: pytest.FixtureRequest, chrome_page: Page):
    t0 = time.perf_counter()
    yield
    duration_ms = round((time.perf_counter() - t0) * 1000, 2)

    # Check if setup or call failed in the latest report entry
    call_report = getattr(request.node, "_rep_call", None)
    setup_report = getattr(request.node, "_rep_setup", None)
    failed_report = call_report if (call_report and call_report.failed) else (
        setup_report if (setup_report and setup_report.failed) else None
    )

    screenshot_rel_path = ""
    status = "PASS"
    details = "Passed"

    if failed_report is not None:
        status = "FAIL"
        details = str(failed_report.longreprtext).strip().splitlines()[-1] if failed_report.longreprtext else "Failed"
        SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        shot_file = SCREENSHOTS_DIR / f"{_safe_filename(request.node.name)}_{stamp}.png"
        try:
            chrome_page.screenshot(path=str(shot_file), full_page=True)
            screenshot_rel_path = shot_file.relative_to(REPORTS_DIR).as_posix()
        except Exception as shot_err:
            details = f"{details} | Screenshot error: {shot_err}"

    _SESSION_RECORDS.append(
        {
            "nodeid": request.node.nodeid,
            "name": request.node.name,
            "status": status,
            "duration_ms": duration_ms,
            "screenshot": screenshot_rel_path,
            "details": details,
        }
    )


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    report = outcome.get_result()
    if report.when == "setup":
        item._rep_setup = report
    elif report.when == "call":
        item._rep_call = report


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if not _SESSION_RECORDS:
        return

    REPORTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = REPORTS_DIR / f"pytest_login_report_{stamp}.json"
    html_path = REPORTS_DIR / f"pytest_login_report_{stamp}.html"

    total_ms = round((time.perf_counter() - _SESSION_START_TS) * 1000, 2)
    passed = sum(1 for r in _SESSION_RECORDS if r["status"] == "PASS")
    failed = sum(1 for r in _SESSION_RECORDS if r["status"] == "FAIL")

    summary = {
        "started_at_utc": _SESSION_STARTED_UTC,
        "total_tests": len(_SESSION_RECORDS),
        "passed": passed,
        "failed": failed,
        "total_duration_ms": total_ms,
        "results": _SESSION_RECORDS,
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    rows = []
    for item in _SESSION_RECORDS:
        badge_bg = "#16a34a" if item["status"] == "PASS" else "#dc2626"
        shot_cell = (
            f"<a href='{html.escape(item['screenshot'])}' target='_blank'>View PNG</a>"
            if item["screenshot"]
            else "-"
        )
        rows.append(
            "<tr>"
            f"<td>{html.escape(item['name'])}</td>"
            f"<td><span style='background:{badge_bg};color:#fff;padding:2px 8px;border-radius:4px;font-weight:600;'>{item['status']}</span></td>"
            f"<td>{item['duration_ms']:.1f} ms</td>"
            f"<td>{shot_cell}</td>"
            f"<td>{html.escape(item['details'])}</td>"
            "</tr>"
        )

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Pytest Playwright Login Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #1f2937; }}
    .cards {{ display: flex; gap: 16px; margin-bottom: 20px; }}
    .card {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px 18px; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border: 1px solid #e5e7eb; padding: 10px; text-align: left; font-size: 14px; }}
    th {{ background: #f9fafb; }}
  </style>
</head>
<body>
  <h1>Pytest Playwright Login Test Report</h1>
  <p>Started (UTC): {html.escape(_SESSION_STARTED_UTC)} | Duration: {total_ms:.1f} ms</p>
  <div class="cards">
    <div class="card"><strong>Total:</strong> {len(_SESSION_RECORDS)}</div>
    <div class="card"><strong>Passed:</strong> {passed}</div>
    <div class="card"><strong>Failed:</strong> {failed}</div>
  </div>
  <table>
    <thead>
      <tr><th>Test Case</th><th>Status</th><th>Duration</th><th>Failure Screenshot</th><th>Details</th></tr>
    </thead>
    <tbody>
      {"".join(rows)}
    </tbody>
  </table>
</body>
</html>
"""
    html_path.write_text(html_content, encoding="utf-8")
    print(f"\nGenerated reports:\n  JSON: {json_path}\n  HTML: {html_path}")
