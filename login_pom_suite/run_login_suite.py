from datetime import datetime, timezone
import html
import json
from pathlib import Path
import time
from typing import Callable

from playwright.sync_api import sync_playwright, expect
from pages import LoginPage, SecurePage

REPORTS_DIR = Path("reports")
VALID_USER = "tomsmith"
VALID_PASS = "SuperSecretPassword!"


def write_reports(results: list[dict], started_at: str, total_duration_ms: float) -> tuple[Path, Path]:
    REPORTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = REPORTS_DIR / f"login_report_{stamp}.json"
    html_path = REPORTS_DIR / f"login_report_{stamp}.html"

    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = sum(1 for r in results if r["status"] == "FAIL")

    summary = {
        "started_at_utc": started_at,
        "total_tests": len(results),
        "passed": passed,
        "failed": failed,
        "total_duration_ms": round(total_duration_ms, 2),
        "results": results,
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    rows_html = []
    for item in results:
        badge_color = "#16a34a" if item["status"] == "PASS" else "#dc2626"
        rows_html.append(
            "<tr>"
            f"<td>{html.escape(item['test_id'])}</td>"
            f"<td>{html.escape(item['name'])}</td>"
            f"<td><span style='background:{badge_color};color:#fff;padding:2px 8px;border-radius:4px;font-weight:600;'>{item['status']}</span></td>"
            f"<td>{item['duration_ms']:.1f} ms</td>"
            f"<td>{html.escape(item['details'])}</td>"
            "</tr>"
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Playwright Login Test Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #1f2937; }}
    .summary {{ display: flex; gap: 16px; margin-bottom: 20px; }}
    .card {{ border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px 18px; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border: 1px solid #e5e7eb; padding: 10px; text-align: left; font-size: 14px; }}
    th {{ background: #f9fafb; }}
  </style>
</head>
<body>
  <h1>Playwright Login Test Execution Report</h1>
  <p>Started (UTC): {html.escape(started_at)} | Total Duration: {total_duration_ms:.1f} ms</p>
  <div class="summary">
    <div class="card"><strong>Total:</strong> {len(results)}</div>
    <div class="card"><strong>Passed:</strong> {passed}</div>
    <div class="card"><strong>Failed:</strong> {failed}</div>
  </div>
  <table>
    <thead>
      <tr><th>ID</th><th>Scenario</th><th>Status</th><th>Duration</th><th>Details</th></tr>
    </thead>
    <tbody>
      {"".join(rows_html)}
    </tbody>
  </table>
</body>
</html>
"""
    html_path.write_text(html_doc, encoding="utf-8")
    return json_path, html_path


def run_suite() -> None:
    started_at = datetime.now(timezone.utc).isoformat()
    suite_start = time.perf_counter()
    results: list[dict] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=150)
        context = browser.new_context()
        page = context.new_page()

        login_page = LoginPage(page)
        secure_page = SecurePage(page)

        def record_case(test_id: str, name: str, fn: Callable[[], str]) -> None:
            t0 = time.perf_counter()
            try:
                detail = fn()
                elapsed = (time.perf_counter() - t0) * 1000
                results.append(
                    {
                        "test_id": test_id,
                        "name": name,
                        "status": "PASS",
                        "duration_ms": round(elapsed, 2),
                        "details": detail,
                    }
                )
                print(f"[PASS] {test_id} - {name} ({elapsed:.1f} ms)")
            except Exception as exc:
                elapsed = (time.perf_counter() - t0) * 1000
                results.append(
                    {
                        "test_id": test_id,
                        "name": name,
                        "status": "FAIL",
                        "duration_ms": round(elapsed, 2),
                        "details": str(exc),
                    }
                )
                print(f"[FAIL] {test_id} - {name}: {exc}")

        try:
            def tc_pos_login() -> str:
                login_page.open().login(VALID_USER, VALID_PASS, submit_with_enter=True)
                secure_page.expect_loaded("You logged into a secure area!")
                msg = secure_page.flash_banner.inner_text().strip()
                secure_page.logout()
                login_page.expect_stayed_on_login("You logged out of the secure area!")
                return f"Verified login & logout: {msg}"

            def tc_neg_bad_password() -> str:
                login_page.open().login(VALID_USER, "WrongPassword123!")
                login_page.expect_stayed_on_login("Your password is invalid!")
                return "Rejected wrong password cleanly"

            def tc_neg_bad_user() -> str:
                login_page.open().login("unknown_user_001", "AnyPassword123!")
                login_page.expect_stayed_on_login("Your username is invalid!")
                return "Rejected unknown user cleanly"

            def tc_sec_protected_route() -> str:
                page.goto(SecurePage.URL, wait_until="domcontentloaded")
                login_page.expect_stayed_on_login("You must login to view the secure area!")
                return "Blocked unauthenticated direct access to /secure"

            def tc_sec_xss_probe() -> str:
                login_page.open().login("<script>window.__xssTriggered = true;</script>", "TestPass123!")
                login_page.expect_stayed_on_login("Your username is invalid!")
                assert not login_page.has_script_execution(), "XSS payload executed or injected script tag"
                return "No script execution or raw <script> tag injection"

            record_case("TC-01", "Valid login & logout via Enter", tc_pos_login)
            record_case("TC-02", "Reject valid user with wrong password", tc_neg_bad_password)
            record_case("TC-03", "Reject non-existent username", tc_neg_bad_user)
            record_case("TC-04", "Block direct access to /secure", tc_sec_protected_route)
            record_case("TC-05", "XSS payload safety check on login", tc_sec_xss_probe)

        finally:
            context.close()
            browser.close()

    total_ms = (time.perf_counter() - suite_start) * 1000
    json_file, html_file = write_reports(results, started_at, total_ms)
    print(f"\nReports saved:\n  JSON: {json_file}\n  HTML: {html_file}")

    if any(r["status"] == "FAIL" for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    run_suite()