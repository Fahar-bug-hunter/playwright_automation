from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import html
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

BASE_URL = "https://the-internet.herokuapp.com"
LOGIN_URL = f"{BASE_URL}/login"
SECURE_URL = f"{BASE_URL}/secure"
AUTH_URL = f"{BASE_URL}/authenticate"

VALID_USER = "tomsmith"
VALID_PASS = "SuperSecretPassword!"

ARTIFACTS_DIR = Path("test_artifacts")
SCREENSHOTS_DIR = ARTIFACTS_DIR / "screenshots"
REPORT_PATH = ARTIFACTS_DIR / "test_report.html"

_PRINT_LOCK = threading.Lock()


def log(scope: str, message: str) -> None:
    with _PRINT_LOCK:
        print(f"[{scope}] {message}")


# ==============================================================================
# 0. HELPER FUNCTIONS (Subject to Unit Testing)
# ==============================================================================
def validate_local_credentials_format(username: str, password: str) -> tuple[bool, str]:
    """Client-side pre-validation helper for unit testing demonstration."""
    if not isinstance(username, str) or not isinstance(password, str):
        return False, "Invalid type"
    if not username.strip():
        return False, "Username cannot be empty"
    if not password:
        return False, "Password cannot be empty"
    if len(username) > 256 or len(password) > 256:
        return False, "Input exceeds maximum allowed length"
    return True, "OK"


def is_expected_redirect_path(url: str, expected_path: str) -> bool:
    """Validates URL path strictly without query/fragment confusion."""
    parsed = urlparse(url)
    return parsed.path.rstrip("/") == expected_path.rstrip("/")


def sanitize_flash_text(raw_text: str) -> str:
    """Strips UI close-button glyph ('×') and extra whitespace from flash messages."""
    return re.sub(r"\s+", " ", raw_text.replace("×", "")).strip()


# ==============================================================================
# 1. UNIT TESTING SUITE (Runs once before browser threads)
# ==============================================================================
def run_unit_tests() -> dict:
    log("UNIT", "Starting isolated unit tests for validation & parsing helpers...")
    steps: list[dict] = []

    def add_step(tc_id: str, detail: str) -> None:
        steps.append({"id": tc_id, "detail": detail, "status": "PASS"})

    # UT-01: Valid credential format
    ok, msg = validate_local_credentials_format(VALID_USER, VALID_PASS)
    assert ok is True and msg == "OK", f"UT-01 failed: {msg}"
    add_step("UT-01", "Valid credential format check passed.")

    # UT-02: Empty / whitespace username
    ok, msg = validate_local_credentials_format("   ", VALID_PASS)
    assert ok is False and "empty" in msg.lower(), f"UT-02 failed: {msg}"
    add_step("UT-02", "Blank/whitespace username rejected.")

    # UT-03: Empty password
    ok, msg = validate_local_credentials_format(VALID_USER, "")
    assert ok is False and "empty" in msg.lower(), f"UT-03 failed: {msg}"
    add_step("UT-03", "Empty password rejected.")

    # UT-04: Boundary overflow (>256 chars)
    ok, msg = validate_local_credentials_format("a" * 257, VALID_PASS)
    assert ok is False and "maximum" in msg.lower(), f"UT-04 failed: {msg}"
    add_step("UT-04", "Boundary length (>256 chars) rejected.")

    # UT-05: Strict path parser
    assert is_expected_redirect_path(f"{SECURE_URL}/", "/secure") is True
    assert is_expected_redirect_path(LOGIN_URL, "/secure") is False
    add_step("UT-05", "Strict redirect path parser verified.")

    # UT-06: Flash text sanitizer
    cleaned = sanitize_flash_text("  You logged into a secure area!\n  × ")
    assert cleaned == "You logged into a secure area!", f"UT-06 failed: {cleaned}"
    add_step("UT-06", "Flash message sanitizer verified.")

    log("UNIT", "[PASS][UT-01..UT-06] All 6 unit test assertions passed.\n")
    return {"name": "UnitTests", "status": "PASSED", "passed": len(steps), "steps": steps, "error": None, "screenshot": None}


# ==============================================================================
# BROWSER LAUNCHER
# ==============================================================================
def _launch_browser(p, browser_name: str):
    name = browser_name.lower()
    if name == "chrome":
        # Uses installed Google Chrome; remove channel="chrome" to use Playwright Chromium
        return p.chromium.launch(channel="chrome", headless=False, slow_mo=100)
    if name == "firefox":
        return p.firefox.launch(headless=False, slow_mo=100)
    if name == "edge":
        return p.chromium.launch(channel="msedge", headless=False, slow_mo=100)
    raise ValueError(f"Unsupported browser: {browser_name}")


def _capture_failure_screenshot(page, browser_name: str) -> str | None:
    try:
        SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_path = SCREENSHOTS_DIR / f"{browser_name.lower()}_failure_{stamp}.png"
        page.screenshot(path=str(file_path), full_page=True)
        log(browser_name, f"[SCREENSHOT] Saved failure screenshot to: {file_path}")
        return str(file_path)
    except Exception as shot_err:
        log(browser_name, f"[SCREENSHOT] Could not capture screenshot: {shot_err}")
        return None


# ==============================================================================
# 2. FULL MULTI-DISCIPLINE TEST SUITE PER BROWSER
# ==============================================================================
def run_all_checks(browser_name: str = "Chrome") -> dict:
    passed_count = 0
    steps: list[dict] = []
    screenshot_path: str | None = None

    def record_pass(test_id: str, detail: str) -> None:
        nonlocal passed_count
        passed_count += 1
        steps.append({"id": test_id, "detail": detail, "status": "PASS"})
        log(browser_name, f"[PASS][{test_id}] {detail}")

    with sync_playwright() as p:
        browser = _launch_browser(p, browser_name)
        context = browser.new_context()
        page = context.new_page()

        try:
            # ------------------------------------------------------------------
            # A. WHITE-BOX TESTING (DOM, Form Attributes, Routing, Cookies)
            # ------------------------------------------------------------------
            t0 = time.perf_counter()
            resp_login = page.goto(LOGIN_URL, wait_until="domcontentloaded")
            load_ms = (time.perf_counter() - t0) * 1000
            assert resp_login and resp_login.status == 200
            record_pass("PERF-01", f"GET /login loaded with HTTP 200 in {load_ms:.1f} ms")

            # WB-01: Verify internal HTML <form> action and HTTP method
            form = page.locator("form#login")
            expect(form).to_be_visible()
            assert form.get_attribute("action") == "/authenticate", "Unexpected form action"
            assert (form.get_attribute("method") or "").lower() == "post", "Form method must be POST"
            record_pass("WB-01", "Internal form structure verified (id='login', method='post', action='/authenticate').")

            # WB-02: Verify input field IDs, names, and password masking type
            user_input = page.locator("input#username")
            pass_input = page.locator("input#password")
            assert user_input.get_attribute("name") == "username"
            assert pass_input.get_attribute("name") == "password"
            assert pass_input.get_attribute("type") == "password", "Password field is not masked!"
            record_pass("WB-02", "Input attributes verified (name='username', name='password', type='password').")

            # WB-03: Inspect pre-auth cookies
            pre_cookies = {c["name"]: c for c in context.cookies()}
            assert "rack.session" in pre_cookies, "Expected session cookie 'rack.session' missing"
            record_pass("WB-03", f"Pre-login session cookie present (HttpOnly={pre_cookies['rack.session'].get('httpOnly')}).")

            # ------------------------------------------------------------------
            # B. POSITIVE & FUNCTIONAL TESTING
            # ------------------------------------------------------------------
            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            t1 = time.perf_counter()
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)
            login_ms = (time.perf_counter() - t1) * 1000
            expect(page.locator("#flash")).to_contain_text("You logged into a secure area!")
            record_pass("POS-01/PERF-02", f"Valid login via button click succeeded in {login_ms:.1f} ms.")

            page.reload(wait_until="domcontentloaded")
            expect(page).to_have_url(SECURE_URL)
            expect(page.locator("h2")).to_contain_text("Secure Area")
            record_pass("POS-02/WB-04", "Authenticated session persisted after browser reload.")

            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            expect(page.locator("#flash")).to_contain_text("You logged out of the secure area!")
            record_pass("POS-03", "Logout succeeded and redirected to /login.")

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            page.get_by_label("Password").press("Enter")
            expect(page).to_have_url(SECURE_URL)
            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            record_pass("POS-04", "Valid login via Enter key and subsequent logout succeeded.")

            # ------------------------------------------------------------------
            # C. NEGATIVE TESTING
            # ------------------------------------------------------------------
            negative_cases = [
                ("NEG-01", "", "", "Your username is invalid!", "Both fields empty"),
                ("NEG-02", VALID_USER, "", "Your password is invalid!", "Valid user + empty password"),
                ("NEG-03", "", VALID_PASS, "Your username is invalid!", "Empty user + valid password"),
                ("NEG-04", VALID_USER, "WrongPass!", "Your password is invalid!", "Valid user + wrong password"),
                ("NEG-05", "unknown_user_xyz", "AnyPass123!", "Your username is invalid!", "Non-existent username"),
                ("NEG-06", VALID_USER, VALID_PASS.lower(), "Your password is invalid!", "Password case-sensitivity check"),
                ("NEG-07", VALID_USER.upper(), VALID_PASS, "Your username is invalid!", "Username case-sensitivity check"),
                ("NEG-08", f" {VALID_USER} ", VALID_PASS, "Your username is invalid!", "Leading/trailing whitespace in username"),
            ]
            for tc_id, u_val, p_val, expected_msg, desc in negative_cases:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(u_val)
                page.get_by_label("Password").fill(p_val)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                expect(page.locator("#flash")).to_contain_text(expected_msg)
                record_pass(tc_id, f"{desc} -> blocked cleanly.")

            # ------------------------------------------------------------------
            # D. BLACK-BOX TESTING (BVA, Equivalence Partitioning, Viewports)
            # ------------------------------------------------------------------
            for length in [1, 255, 1000]:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill("u" * length)
                page.get_by_label("Password").fill("p" * length)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                expect(page.locator("#flash")).to_contain_text("Your username is invalid!")
            record_pass("BB-01", "Boundary Value Analysis (1, 255, 1000 chars) handled without crash or HTTP 500.")

            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            page.get_by_label("Username").fill("سید_فہر_🔥_テスト")
            page.get_by_label("Password").fill("پاسورڈ123🔒")
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(LOGIN_URL)
            expect(page.locator("#flash")).to_contain_text("Your username is invalid!")
            record_pass("BB-02", "Unicode / Urdu / Emoji input handled gracefully.")

            for vp_name, width, height in [
                ("Mobile", 390, 844),
                ("Tablet", 768, 1024),
                ("Desktop", 1280, 800),
            ]:
                page.set_viewport_size({"width": width, "height": height})
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                expect(page.get_by_label("Username")).to_be_visible()
                expect(page.get_by_label("Password")).to_be_visible()
                expect(page.get_by_role("button", name="Login")).to_be_visible()
            record_pass("BB-03", "Responsive layout verified across Mobile (390x844), Tablet (768x1024), Desktop (1280x800).")

            # ------------------------------------------------------------------
            # E. SECURITY & PENETRATION TESTING
            # ------------------------------------------------------------------
            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            expect(page.locator("#flash")).to_contain_text("You must login to view the secure area!")
            record_pass("SEC-01", "Forced browsing to /secure without session blocked and redirected.")

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)
            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            page.go_back(wait_until="domcontentloaded")
            page.reload(wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            record_pass("SEC-02", "Browser Back + Reload after logout cannot revive protected session.")

            attack_payloads = [
                ("XSS-Script", "<script>window.__xss_pwned=1;</script>"),
                ("XSS-ImgOnError", "<img src=x onerror='window.__xss_pwned=1'>"),
                ("SQLi-AuthBypass", "' OR '1'='1' -- "),
                ("SQLi-Union", "admin' UNION SELECT 1,2,3--"),
                ("SSTI-Probe", "{{7*7}}${7*7}"),
                ("Path-Traversal", "../../../../etc/passwd"),
            ]
            for attack_name, payload in attack_payloads:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(payload)
                page.get_by_label("Password").fill(payload)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                assert not page.evaluate("Boolean(window.__xss_pwned)"), f"XSS executed for {attack_name}!"
                assert page.locator("form script, #flash script, #flash img").count() == 0
                assert "49" not in sanitize_flash_text(page.locator("#flash").inner_text())
            record_pass("SEC-03/PEN-01", "XSS, SQLi, SSTI, and Path Traversal payloads neutralized.")

            resp_headers = {k.lower(): v for k, v in resp_login.headers.items()}
            present_sec_headers = [
                h for h in ["x-frame-options", "x-content-type-options", "content-security-policy", "strict-transport-security"]
                if h in resp_headers
            ]
            record_pass("PEN-02", f"Security header audit completed (Present: {present_sec_headers or 'None - informational'}).")

            # ------------------------------------------------------------------
            # F. API TESTING (Direct HTTP Requests via Playwright APIRequestContext)
            # ------------------------------------------------------------------
            api_ctx = p.request.new_context()
            try:
                res_ok = api_ctx.post(AUTH_URL, form={"username": VALID_USER, "password": VALID_PASS})
                assert res_ok.status in (200, 302)
                assert "You logged into a secure area!" in res_ok.text()
                record_pass("API-01", f"POST /authenticate valid credentials -> HTTP {res_ok.status}.")

                res_bad = api_ctx.post(AUTH_URL, form={"username": "invalid_api_user", "password": "wrong"})
                assert res_bad.status in (200, 302, 401)
                assert "Your username is invalid!" in res_bad.text()
                record_pass("API-02", f"POST /authenticate invalid credentials -> HTTP {res_bad.status}.")

                res_empty = api_ctx.post(AUTH_URL, form={})
                assert res_empty.status in (200, 302, 400, 422)
                record_pass("API-03", f"POST /authenticate empty payload handled safely -> HTTP {res_empty.status}.")

                res_get = api_ctx.get(AUTH_URL)
                assert res_get.status in (404, 405), f"Unexpected GET /authenticate status: {res_get.status}"
                res_del = api_ctx.delete(AUTH_URL)
                assert res_del.status in (404, 405), f"Unexpected DELETE /authenticate status: {res_del.status}"
                record_pass("API-04", f"Unsupported methods blocked (GET={res_get.status}, DELETE={res_del.status}).")
            finally:
                api_ctx.dispose()

            log(browser_name, f"COMPLETED ALL {passed_count} CHECKS SUCCESSFULLY.")
            return {
                "name": browser_name,
                "status": "PASSED",
                "passed": passed_count,
                "steps": steps,
                "error": None,
                "screenshot": None,
            }

        except Exception as exc:
            screenshot_path = _capture_failure_screenshot(page, browser_name)
            log(browser_name, f"[FAIL] Execution failed: {exc}")
            return {
                "name": browser_name,
                "status": "FAILED",
                "passed": passed_count,
                "steps": steps,
                "error": str(exc),
                "screenshot": screenshot_path,
            }

        finally:
            context.close()
            browser.close()


# ==============================================================================
# 3. HTML REPORT GENERATOR
# ==============================================================================
def generate_html_report(records: list[dict], total_sec: float) -> Path:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    total_passed = sum(r["passed"] for r in records)
    overall_status = "PASSED" if all(r["status"] == "PASSED" for r in records) else "FAILED"
    badge_color = "#16a34a" if overall_status == "PASSED" else "#dc2626"

    sections_html = []
    for rec in records:
        st_color = "#16a34a" if rec["status"] == "PASSED" else "#dc2626"
        rows_html = "\n".join(
            f"<tr><td><code>{html.escape(s['id'])}</code></td>"
            f"<td><span style='color:#16a34a;font-weight:600;'>{html.escape(s['status'])}</span></td>"
            f"<td>{html.escape(s['detail'])}</td></tr>"
            for s in rec["steps"]
        )
        error_block = ""
        if rec.get("error"):
            shot_link = ""
            if rec.get("screenshot"):
                rel_shot = Path(rec["screenshot"]).relative_to(ARTIFACTS_DIR)
                shot_link = (
                    f"<p><strong>Failure Screenshot:</strong> "
                    f"<a href='{html.escape(str(rel_shot))}' target='_blank'>{html.escape(str(rel_shot))}</a></p>"
                )
            error_block = (
                f"<div style='background:#fef2f2;border:1px solid #fecaca;padding:12px;border-radius:8px;margin-bottom:12px;color:#991b1b;'>"
                f"<strong>Error:</strong> {html.escape(rec['error'])}{shot_link}</div>"
            )

        sections_html.append(
            f"<div class='card'>"
            f"<div class='card-header'><h2>{html.escape(rec['name'])}</h2>"
            f"<span class='badge' style='background:{st_color};'>{html.escape(rec['status'])} ({rec['passed']} passed)</span></div>"
            f"{error_block}"
            f"<table><thead><tr><th>Test ID</th><th>Status</th><th>Details</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table></div>"
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Cross-Browser QA & Security Report</title>
<style>
  body {{ font-family: Arial, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px; }}
  .container {{ max-width: 1050px; margin: 0 auto; }}
  .summary {{ background: #fff; padding: 20px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,.1); margin-bottom: 20px; }}
  .badge {{ color: #fff; padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 700; }}
  .card {{ background: #fff; padding: 20px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,.1); margin-bottom: 20px; }}
  .card-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #e2e8f0; }}
  th {{ background: #f1f5f9; }}
</style>
</head>
<body>
<div class='container'>
  <div class='summary'>
    <div style='display:flex;justify-content:space-between;align-items:center;'>
      <h1>Cross-Browser Test Execution Report</h1>
      <span class='badge' style='background:{badge_color};'>{overall_status}</span>
    </div>
    <p><strong>Generated:</strong> {html.escape(generated_at)} &nbsp;|&nbsp;
       <strong>Total Passed Checks:</strong> {total_passed} &nbsp;|&nbsp;
       <strong>Duration:</strong> {total_sec:.2f}s</p>
  </div>
  {''.join(sections_html)}
</div>
</body>
</html>"""

    REPORT_PATH.write_text(html_doc, encoding="utf-8")
    return REPORT_PATH


# ==============================================================================
# 4. PARALLEL EXECUTION RUNNER
# ==============================================================================
def run_parallel_browsers(browsers: list[str] | None = None) -> None:
    suite_start = time.perf_counter()
    unit_result = run_unit_tests()

    target_browsers = browsers or ["Chrome", "Firefox", "Edge"]
    results_by_name: dict[str, dict] = {}

    with ThreadPoolExecutor(max_workers=len(target_browsers)) as executor:
        future_to_browser = {
            executor.submit(run_all_checks, name): name for name in target_browsers
        }
        for future in as_completed(future_to_browser):
            name = future_to_browser[future]
            results_by_name[name] = future.result()

    total_sec = time.perf_counter() - suite_start
    ordered_records = [unit_result] + [results_by_name[b] for b in target_browsers]
    report_file = generate_html_report(ordered_records, total_sec)

    print("\n================ COMPREHENSIVE PARALLEL SUITE SUMMARY ================")
    for name in target_browsers:
        rec = results_by_name[name]
        extra = f" | Screenshot: {rec['screenshot']}" if rec.get("screenshot") else ""
        print(f"- {name:8s}: {rec['status']} ({rec['passed']} checks){extra}")
    print(f"Total Execution Time: {total_sec:.2f}s")
    print(f"HTML Report Saved  : {report_file.resolve()}")
    print("======================================================================")

    failed_browsers = [name for name in target_browsers if results_by_name[name]["status"] != "PASSED"]
    if failed_browsers:
        raise RuntimeError(f"Suite failed on: {', '.join(failed_browsers)}")


if __name__ == "__main__":
    run_parallel_browsers(["Chrome", "Firefox", "Edge"])