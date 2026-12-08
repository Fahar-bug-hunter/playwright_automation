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
NOT_FOUND_URL = f"{BASE_URL}/nonexistent_route_404_check"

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
def validate_local_credentials_format(username: str | None, password: str | None) -> tuple[bool, str]:
    """Client-side pre-validation helper for unit testing."""
    if not isinstance(username, str) or not isinstance(password, str):
        return False, "Invalid type: username and password must be strings"
    if "\x00" in username or "\x00" in password:
        return False, "Null bytes are not allowed"
    if any(ch in username for ch in ("\r", "\n")) or any(ch in password for ch in ("\r", "\n")):
        return False, "CRLF characters are not allowed"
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


def classify_http_status(status_code: int) -> str:
    """Categorizes HTTP status codes for API assertions."""
    if 200 <= status_code < 300:
        return "SUCCESS"
    if 300 <= status_code < 400:
        return "REDIRECT"
    if 400 <= status_code < 500:
        return "CLIENT_ERROR"
    if 500 <= status_code < 600:
        return "SERVER_ERROR"
    return "UNKNOWN"


def mask_sensitive_value(secret: str, visible_prefix: int = 2) -> str:
    """Masks sensitive credentials before logging."""
    if not secret:
        return ""
    if len(secret) <= visible_prefix:
        return "*" * len(secret)
    return secret[:visible_prefix] + ("*" * (len(secret) - visible_prefix))


# ==============================================================================
# 1. UNIT TESTING SUITE (15 Isolated Tests)
# ==============================================================================
def run_unit_tests() -> dict:
    log("UNIT", "Starting isolated unit tests (15 cases)...")
    steps: list[dict] = []

    def add_step(tc_id: str, category: str, detail: str) -> None:
        steps.append({"id": tc_id, "category": category, "detail": detail, "status": "PASS"})

    ok, msg = validate_local_credentials_format(VALID_USER, VALID_PASS)
    assert ok is True and msg == "OK"
    add_step("UT-01", "Unit", "Valid credential format accepted.")

    ok, msg = validate_local_credentials_format("   \t  ", VALID_PASS)
    assert ok is False and "empty" in msg.lower()
    add_step("UT-02", "Unit", "Whitespace-only username rejected.")

    ok, msg = validate_local_credentials_format(VALID_USER, "")
    assert ok is False and "empty" in msg.lower()
    add_step("UT-03", "Unit", "Empty password rejected.")

    ok, msg = validate_local_credentials_format(None, VALID_PASS)
    assert ok is False and "invalid type" in msg.lower()
    add_step("UT-04", "Unit", "None/Null username type rejected safely.")

    ok, msg = validate_local_credentials_format(VALID_USER, 12345)  # type: ignore[arg-type]
    assert ok is False and "invalid type" in msg.lower()
    add_step("UT-05", "Unit", "Non-string integer password type rejected safely.")

    ok, msg = validate_local_credentials_format("admin\x00", VALID_PASS)
    assert ok is False and "null bytes" in msg.lower()
    add_step("UT-06", "Unit", "Null-byte injection string rejected.")

    ok, msg = validate_local_credentials_format("admin\r\nSet-Cookie: evil=1", VALID_PASS)
    assert ok is False and "crlf" in msg.lower()
    add_step("UT-07", "Unit", "CRLF header injection attempt rejected.")

    ok, msg = validate_local_credentials_format("a" * 256, "b" * 256)
    assert ok is True
    add_step("UT-08", "Unit", "Exact 256-char upper boundary accepted.")

    ok, msg = validate_local_credentials_format("a" * 257, VALID_PASS)
    assert ok is False and "maximum" in msg.lower()
    add_step("UT-09", "Unit", "257-char username overflow rejected.")

    ok, msg = validate_local_credentials_format(VALID_USER, "p" * 257)
    assert ok is False and "maximum" in msg.lower()
    add_step("UT-10", "Unit", "257-char password overflow rejected.")

    assert is_expected_redirect_path(f"{SECURE_URL}/?ref=1#top", "/secure") is True
    assert is_expected_redirect_path(LOGIN_URL, "/secure") is False
    add_step("UT-11", "Unit", "Strict URL path matcher verified.")

    cleaned = sanitize_flash_text("  You logged into a secure area!\n  × ")
    assert cleaned == "You logged into a secure area!"
    add_step("UT-12", "Unit", "Flash banner sanitizer stripped glyph and newlines.")

    assert classify_http_status(200) == "SUCCESS"
    assert classify_http_status(302) == "REDIRECT"
    assert classify_http_status(405) == "CLIENT_ERROR"
    assert classify_http_status(500) == "SERVER_ERROR"
    assert classify_http_status(999) == "UNKNOWN"
    add_step("UT-13", "Unit", "HTTP status classifier verified across 2xx/3xx/4xx/5xx/unknown.")

    assert mask_sensitive_value("SuperSecretPassword!") == "Su******************"
    add_step("UT-14", "Unit", "Credential masking helper verified.")

    assert mask_sensitive_value("") == "" and mask_sensitive_value("ab") == "**"
    add_step("UT-15", "Unit", "Credential masking edge cases (empty & short strings) verified.")

    log("UNIT", "[PASS][UT-01..UT-15] All 15 unit tests passed.\n")
    return {
        "name": "UnitTests",
        "status": "PASSED",
        "passed": len(steps),
        "steps": steps,
        "error": None,
        "screenshot": None,
    }


# ==============================================================================
# BROWSER LAUNCHER & SCREENSHOT HELPER
# ==============================================================================
def _launch_browser(p, browser_name: str):
    name = browser_name.lower()
    if name == "chrome":
        return p.chromium.launch(channel="chrome", headless=False, slow_mo=25)
    if name == "firefox":
        return p.firefox.launch(headless=False, slow_mo=25)
    if name == "edge":
        return p.chromium.launch(channel="msedge", headless=False, slow_mo=25)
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
# 2. FULL 100+ CHECK MULTI-DISCIPLINE TEST SUITE PER BROWSER
# ==============================================================================
def run_all_checks(browser_name: str = "Chrome") -> dict:
    passed_count = 0
    steps: list[dict] = []
    console_errors: list[str] = []
    page_errors: list[str] = []

    def record_pass(test_id: str, category: str, detail: str) -> None:
        nonlocal passed_count
        passed_count += 1
        steps.append({"id": test_id, "category": category, "detail": detail, "status": "PASS"})
        log(browser_name, f"[PASS][{test_id}] ({category}) {detail}")

    with sync_playwright() as p:
        browser = _launch_browser(p, browser_name)
        context = browser.new_context()
        page = context.new_page()

        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        try:
            # ==================================================================
            # SECTION A: PERFORMANCE & TELEMETRY (6 Cases: PERF-01 .. PERF-06)
            # ==================================================================
            t0 = time.perf_counter()
            resp_login = page.goto(LOGIN_URL, wait_until="domcontentloaded")
            load_ms = (time.perf_counter() - t0) * 1000
            assert resp_login and resp_login.status == 200
            record_pass("PERF-01", "Performance", f"GET /login returned HTTP 200 in {load_ms:.1f} ms.")

            nav_metrics = page.evaluate("""() => {
                const nav = performance.getEntriesByType('navigation')[0];
                return nav ? {
                    ttfb: nav.responseStart - nav.requestStart,
                    domInteractive: nav.domInteractive,
                    domComplete: nav.domComplete
                } : null;
            }""")
            assert nav_metrics is not None and nav_metrics["domComplete"] >= 0
            record_pass("PERF-02", "Performance", f"Navigation Timing TTFB={nav_metrics['ttfb']:.1f} ms, domComplete={nav_metrics['domComplete']:.1f} ms.")

            res_count = page.evaluate("() => performance.getEntriesByType('resource').length")
            assert res_count >= 1
            record_pass("PERF-03", "Performance", f"Loaded {res_count} static sub-resources cleanly.")

            t_reload = time.perf_counter()
            page.reload(wait_until="domcontentloaded")
            reload_ms = (time.perf_counter() - t_reload) * 1000
            assert reload_ms < 15000
            record_pass("PERF-04", "Performance", f"Cached page reload completed in {reload_ms:.1f} ms.")

            # ==================================================================
            # SECTION B: WHITE-BOX TESTING (14 Cases: WB-01 .. WB-14)
            # ==================================================================
            form = page.locator("form#login")
            expect(form).to_be_visible()
            record_pass("WB-01", "White-Box", "Form element <form id='login'> exists and is visible.")

            assert form.get_attribute("action") == "/authenticate"
            record_pass("WB-02", "White-Box", "Form action attribute strictly equals '/authenticate'.")

            assert (form.get_attribute("method") or "").lower() == "post"
            record_pass("WB-03", "White-Box", "Form HTTP method strictly equals 'POST'.")

            user_input = page.locator("input#username")
            assert user_input.get_attribute("name") == "username"
            assert (user_input.get_attribute("type") or "text").lower() == "text"
            record_pass("WB-04", "White-Box", "Username input has name='username' and type='text'.")

            pass_input = page.locator("input#password")
            assert pass_input.get_attribute("name") == "password"
            assert pass_input.get_attribute("type") == "password"
            record_pass("WB-05", "White-Box", "Password input has name='password' and type='password' masking.")

            submit_btn = page.locator("form#login button[type='submit']")
            expect(submit_btn).to_be_visible()
            record_pass("WB-06", "White-Box", "Submit button has explicit type='submit' inside form#login.")

            assert page.locator("meta[charset]").count() >= 1
            record_pass("WB-07", "White-Box", "HTML document declares <meta charset> encoding.")

            assert page.locator("footer, #page-footer").count() >= 1
            record_pass("WB-08", "White-Box", "Page footer container (#page-footer) verified in DOM.")

            assert page.locator("a[href*='github.com']").count() >= 1
            record_pass("WB-09", "White-Box", "External GitHub fork ribbon link verified in DOM.")

            pre_cookies = {c["name"]: c for c in context.cookies()}
            assert "rack.session" in pre_cookies
            pre_session_val = pre_cookies["rack.session"]["value"]
            record_pass("WB-10", "White-Box", "Pre-login session cookie 'rack.session' exists.")

            assert pre_cookies["rack.session"].get("httpOnly") is True
            record_pass("WB-11", "White-Box", "Session cookie enforces HttpOnly=True flag.")

            doc_cookie_str = page.evaluate("() => document.cookie")
            assert "rack.session" not in doc_cookie_str
            record_pass("WB-12", "White-Box", "document.cookie cannot read HttpOnly 'rack.session' cookie.")

            # ==================================================================
            # SECTION C: ACCESSIBILITY & USABILITY (8 Cases: A11Y-01 .. A11Y-08)
            # ==================================================================
            assert page.locator("label[for='username']").count() == 1
            record_pass("A11Y-01", "Accessibility", "Explicit <label for='username'> bound to input#username.")

            assert page.locator("label[for='password']").count() == 1
            record_pass("A11Y-02", "Accessibility", "Explicit <label for='password'> bound to input#password.")

            assert "The Internet" in page.title()
            record_pass("A11Y-03", "Accessibility", "Document <title> is non-empty and descriptive.")

            expect(page.locator("h2")).to_have_text("Login Page")
            record_pass("A11Y-04", "Accessibility", "Primary heading <h2> accurately describes Login Page.")

            expect(page.locator("h4.subheader")).to_contain_text(VALID_USER)
            record_pass("A11Y-05", "Accessibility", "Subheader helper instructions visible for user guidance.")

            user_input.focus()
            assert page.evaluate("document.activeElement.id") == "username"
            record_pass("A11Y-06", "Accessibility", "Username field receives programmatic keyboard focus.")

            page.keyboard.press("Tab")
            assert page.evaluate("document.activeElement.id") == "password"
            record_pass("A11Y-07", "Accessibility", "Tab key moves focus sequentially from username to password.")

            expect(page.get_by_role("button", name="Login")).to_be_enabled()
            record_pass("A11Y-08", "Accessibility", "Login button exposes accessible ARIA role='button' and enabled state.")

            # ==================================================================
            # SECTION D: POSITIVE & FUNCTIONAL TESTING (12 Cases: POS-01 .. POS-12)
            # ==================================================================
            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            t1 = time.perf_counter()
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)
            login_ms = (time.perf_counter() - t1) * 1000
            record_pass("POS-01/PERF-05", "Positive", f"Valid login via button click redirected to /secure in {login_ms:.1f} ms.")

            expect(page.locator("#flash")).to_contain_text("You logged into a secure area!")
            record_pass("POS-02", "Positive", "Success flash banner displayed after login.")

            assert "success" in (page.locator("#flash").get_attribute("class") or "")
            record_pass("POS-03", "Positive", "Flash banner uses 'success' CSS class indicator.")

            expect(page.locator("h2")).to_contain_text("Secure Area")
            record_pass("POS-04", "Positive", "Secure Area <h2> heading rendered post-login.")

            expect(page.locator("h4.subheader")).to_contain_text("Welcome to the Secure Area")
            record_pass("POS-05", "Positive", "Secure Area welcome subheader message verified.")

            post_cookies = {c["name"]: c for c in context.cookies()}
            assert post_cookies["rack.session"]["value"] != pre_session_val
            record_pass("WB-13", "White-Box", "Session cookie rotated/regenerated after login (anti-session-fixation).")

            page.reload(wait_until="domcontentloaded")
            expect(page).to_have_url(SECURE_URL)
            record_pass("POS-06", "Positive", "Authenticated session persisted across page reload.")

            second_tab = context.new_page()
            try:
                second_tab.goto(SECURE_URL, wait_until="domcontentloaded")
                expect(second_tab).to_have_url(SECURE_URL)
                expect(second_tab.locator("h2")).to_contain_text("Secure Area")
            finally:
                second_tab.close()
            record_pass("POS-07", "Positive", "Authenticated session shared across secondary browser tab.")

            t_logout = time.perf_counter()
            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            logout_ms = (time.perf_counter() - t_logout) * 1000
            record_pass("POS-08/PERF-06", "Positive", f"Logout link redirected back to /login in {logout_ms:.1f} ms.")

            expect(page.locator("#flash")).to_contain_text("You logged out of the secure area!")
            record_pass("POS-09", "Positive", "Logout confirmation flash banner verified.")

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            page.get_by_label("Password").press("Enter")
            expect(page).to_have_url(SECURE_URL)
            record_pass("POS-10", "Positive", "Login submitted successfully by pressing Enter in password input.")

            close_btn = page.locator("#flash a.close")
            if close_btn.count() > 0:
                close_btn.click()
            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            record_pass("POS-11", "Positive", "Flash banner close action and subsequent logout succeeded.")

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)
            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            record_pass("POS-12", "Positive", "Immediate re-login lifecycle after logout succeeded.")

            # ==================================================================
            # SECTION E: NEGATIVE TESTING (20 Cases: NEG-01 .. NEG-20)
            # ==================================================================
            negative_cases = [
                ("NEG-01", "", "", "Your username is invalid!", "Both fields empty"),
                ("NEG-02", VALID_USER, "", "Your password is invalid!", "Valid username + empty password"),
                ("NEG-03", "", VALID_PASS, "Your username is invalid!", "Empty username + valid password"),
                ("NEG-04", " ", " ", "Your username is invalid!", "Single space in both fields"),
                ("NEG-05", "     ", "     ", "Your username is invalid!", "Multiple spaces in both fields"),
                ("NEG-06", VALID_USER, "WrongPass!", "Your password is invalid!", "Valid username + wrong password"),
                ("NEG-07", "unknown_user_xyz", "AnyPass123!", "Your username is invalid!", "Non-existent username"),
                ("NEG-08", VALID_USER, VALID_PASS.lower(), "Your password is invalid!", "All-lowercase password"),
                ("NEG-09", VALID_USER, VALID_PASS.upper(), "Your password is invalid!", "All-uppercase password"),
                ("NEG-10", VALID_USER.upper(), VALID_PASS, "Your username is invalid!", "All-uppercase username"),
                ("NEG-11", VALID_USER.capitalize(), VALID_PASS, "Your username is invalid!", "Title-case username"),
                ("NEG-12", f" {VALID_USER}", VALID_PASS, "Your username is invalid!", "Leading space on username"),
                ("NEG-13", f"{VALID_USER} ", VALID_PASS, "Your username is invalid!", "Trailing space on username"),
                ("NEG-14", VALID_USER, f" {VALID_PASS}", "Your password is invalid!", "Leading space on password"),
                ("NEG-15", VALID_USER, f"{VALID_PASS} ", "Your password is invalid!", "Trailing space on password"),
                ("NEG-16", VALID_PASS, VALID_USER, "Your username is invalid!", "Swapped username and password"),
                ("NEG-17", VALID_USER, VALID_USER, "Your password is invalid!", "Username entered as password"),
                ("NEG-18", VALID_USER[:-1], VALID_PASS, "Your username is invalid!", "Truncated username (missing last char)"),
                ("NEG-19", VALID_USER, VALID_PASS[:-1], "Your password is invalid!", "Truncated password (missing last char)"),
                ("NEG-20", "0", "0", "Your username is invalid!", "Numeric zero credentials"),
            ]
            for tc_id, u_val, p_val, expected_msg, desc in negative_cases:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(u_val)
                page.get_by_label("Password").fill(p_val)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                expect(page.locator("#flash")).to_contain_text(expected_msg)
                assert "error" in (page.locator("#flash").get_attribute("class") or "")
                record_pass(tc_id, "Negative", f"{desc} -> rejected with error banner.")

            # ==================================================================
            # SECTION F: BLACK-BOX TESTING (16 Cases: BB-01 .. BB-16)
            # ==================================================================
            for idx, length in enumerate([1, 2, 64, 255, 256, 2000], start=1):
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill("u" * length)
                page.get_by_label("Password").fill("p" * length)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                expect(page.locator("#flash")).to_contain_text("Your username is invalid!")
                record_pass(f"BB-0{idx}", "Black-Box", f"Boundary length={length} chars handled cleanly without crash.")

            charset_cases = [
                ("BB-07", "سید_فہر_عباس", "پاسورڈ_۱۲۳", "Urdu RTL script characters"),
                ("BB-08", "テストユーザー", "パスワード123", "Japanese CJK multi-byte characters"),
                ("BB-09", "user_🔥_🚀_🛡️", "pass_🔒_🔑", "UTF-8 Emoji characters"),
                ("BB-10", "!@#$%^&*()_+-=[]{}|;:,.<>?", "~`!@#$%^&*()_+", "ASCII punctuation & symbol matrix"),
            ]
            for tc_id, u_str, p_str, label in charset_cases:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(u_str)
                page.get_by_label("Password").fill(p_str)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                expect(page.locator("#flash")).to_contain_text("Your username is invalid!")
                record_pass(tc_id, "Black-Box", f"{label} processed safely.")

            viewports = [
                ("BB-11", "Mobile-Small (320x568)", 320, 568),
                ("BB-12", "Mobile-Modern (390x844)", 390, 844),
                ("BB-13", "Tablet-Portrait (768x1024)", 768, 1024),
                ("BB-14", "Desktop-FullHD (1920x1080)", 1920, 1080),
            ]
            for tc_id, vp_label, w, h in viewports:
                page.set_viewport_size({"width": w, "height": h})
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                expect(page.get_by_label("Username")).to_be_visible()
                expect(page.get_by_label("Password")).to_be_visible()
                expect(page.get_by_role("button", name="Login")).to_be_visible()
                record_pass(tc_id, "Black-Box", f"Responsive layout verified on {vp_label}.")
            page.set_viewport_size({"width": 1280, "height": 800})

            for zoom_pct in ["50%", "150%", "100%"]:
                page.evaluate(f"document.body.style.zoom = '{zoom_pct}'")
                expect(page.get_by_role("button", name="Login")).to_be_visible()
            record_pass("BB-15", "Black-Box", "Form controls remain visible across 50%, 100%, and 150% zoom.")

            resp_404 = page.goto(NOT_FOUND_URL, wait_until="domcontentloaded")
            assert resp_404 and resp_404.status == 404
            record_pass("BB-16", "Black-Box", "Non-existent route properly returns HTTP 404 Not Found.")

            # ==================================================================
            # SECTION G: SECURITY & PENETRATION TESTING (18 Cases: SEC-01 .. PEN-14)
            # ==================================================================
            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            expect(page.locator("#flash")).to_contain_text("You must login to view the secure area!")
            record_pass("SEC-01", "Security", "Forced browsing to /secure without authentication blocked.")

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)
            context.clear_cookies()
            page.reload(wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            record_pass("SEC-02", "Security", "Deleting session cookie immediately revokes access to /secure.")

            context.add_cookies([{
                "name": "rack.session",
                "value": "forged_invalid_session_token_1234567890",
                "url": BASE_URL,
            }])
            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            record_pass("SEC-03", "Security", "Forged/tampered 'rack.session' cookie rejected.")

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)
            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            page.go_back(wait_until="domcontentloaded")
            page.reload(wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            record_pass("SEC-04", "Security", "Browser Back + Reload after logout cannot revive session.")

            pen_vectors = [
                ("PEN-01", "XSS <script> tag", "<script>window.__xss_pwned=1;</script>"),
                ("PEN-02", "XSS <img onerror>", "<img src=x onerror='window.__xss_pwned=1'>"),
                ("PEN-03", "XSS <svg onload>", "<svg/onload='window.__xss_pwned=1'>"),
                ("PEN-04", "XSS javascript: URI", "javascript:window.__xss_pwned=1"),
                ("PEN-05", "SQLi Classic Tautology", "' OR '1'='1' -- "),
                ("PEN-06", "SQLi UNION SELECT", "admin' UNION SELECT 1,2,3--"),
                ("PEN-07", "SQLi Boolean Blind", "tomsmith' AND 1=1--"),
                ("PEN-08", "NoSQL Operator Injection", '{"$ne": null}'),
                ("PEN-09", "OS Command Injection", "tomsmith; cat /etc/passwd"),
                ("PEN-10", "LDAP Filter Injection", "*)(uid=*))(|(uid=*"),
                ("PEN-11", "SSTI Template Injection", "{{7*7}}${7*7}"),
                ("PEN-12", "Path Traversal Probe", "../../../../etc/passwd"),
            ]
            for tc_id, vec_name, payload in pen_vectors:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(payload)
                page.get_by_label("Password").fill(payload)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                assert not page.evaluate("Boolean(window.__xss_pwned)"), f"XSS triggered on {vec_name}"
                assert page.locator("form script, #flash script, #flash img, #flash svg").count() == 0
                assert "49" not in sanitize_flash_text(page.locator("#flash").inner_text())
                record_pass(tc_id, "Penetration", f"{vec_name} neutralized cleanly.")

            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            secret_probe = "UniqueProbePass98765!"
            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(secret_probe)
            page.get_by_role("button", name="Login").click()
            assert secret_probe not in page.content()
            record_pass("PEN-13", "Penetration", "Submitted password never reflected in response HTML source.")

            resp_headers = {k.lower(): v for k, v in resp_login.headers.items()}
            present_sec_headers = [
                h for h in ["x-frame-options", "x-content-type-options", "content-security-policy", "strict-transport-security"]
                if h in resp_headers
            ]
            record_pass("PEN-14", "Penetration", f"HTTP security header audit completed (Present: {present_sec_headers or 'None - informational'}).")

            # ==================================================================
            # SECTION H: NETWORK RESILIENCE TESTING (3 Cases: NET-01 .. NET-03)
            # ==================================================================
            def slow_route(route):
                time.sleep(0.20)
                route.continue_()

            page.route("**/authenticate", slow_route)
            try:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(VALID_USER)
                page.get_by_label("Password").fill(VALID_PASS)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(SECURE_URL)
                page.get_by_role("link", name="Logout").click()
            finally:
                page.unroute("**/authenticate", slow_route)
            record_pass("NET-01", "Network", "Simulated 200ms network delay handled without race condition.")

            failed_assets: list[str] = []
            page.on("response", lambda r: failed_assets.append(f"{r.status}:{r.url}") if r.status >= 400 and "nonexistent" not in r.url else None)
            page.goto(LOGIN_URL, wait_until="networkidle")
            assert len(failed_assets) == 0, f"Broken assets found: {failed_assets}"
            record_pass("NET-02", "Network", "All static CSS/JS/font assets loaded with HTTP < 400.")

            assert page.url.startswith("https://")
            record_pass("NET-03", "Network", "Transport protocol verified as HTTPS.")

            # ==================================================================
            # SECTION I: API & FUZZ TESTING (10 Cases: API-01 .. API-10)
            # ==================================================================
            api_ctx = p.request.new_context()
            try:
                res_ok = api_ctx.post(AUTH_URL, form={"username": VALID_USER, "password": VALID_PASS})
                assert res_ok.status in (200, 302)
                assert "You logged into a secure area!" in res_ok.text()
                record_pass("API-01", "API", f"POST /authenticate valid credentials -> HTTP {res_ok.status}.")

                res_bad = api_ctx.post(AUTH_URL, form={"username": "invalid_api_user", "password": "wrong"})
                assert res_bad.status in (200, 302, 401)
                assert "Your username is invalid!" in res_bad.text()
                record_pass("API-02", "API", f"POST /authenticate invalid user -> HTTP {res_bad.status}.")

                res_bad_pw = api_ctx.post(AUTH_URL, form={"username": VALID_USER, "password": "wrong"})
                assert "Your password is invalid!" in res_bad_pw.text()
                record_pass("API-03", "API", f"POST /authenticate invalid password -> HTTP {res_bad_pw.status}.")

                res_empty = api_ctx.post(AUTH_URL, form={})
                assert res_empty.status < 500
                record_pass("API-04", "API", f"POST /authenticate empty form body -> HTTP {res_empty.status}.")

                res_only_u = api_ctx.post(AUTH_URL, form={"username": VALID_USER})
                assert res_only_u.status < 500
                record_pass("API-05", "API", f"POST /authenticate missing password key -> HTTP {res_only_u.status}.")

                res_only_p = api_ctx.post(AUTH_URL, form={"password": VALID_PASS})
                assert res_only_p.status < 500
                record_pass("API-06", "API", f"POST /authenticate missing username key -> HTTP {res_only_p.status}.")

                res_extra = api_ctx.post(AUTH_URL, form={"username": VALID_USER, "password": VALID_PASS, "role": "superadmin", "isAdmin": "true"})
                assert res_extra.status < 500
                record_pass("API-07", "API", f"Mass-assignment extra parameters ignored safely -> HTTP {res_extra.status}.")

                res_json = api_ctx.post(AUTH_URL, data={"username": VALID_USER, "password": VALID_PASS})
                assert res_json.status < 500
                record_pass("API-08", "API", f"JSON Content-Type fuzzing handled without 5xx -> HTTP {res_json.status}.")

                for verb_name, req_fn in [("GET", api_ctx.get), ("PUT", api_ctx.put), ("DELETE", api_ctx.delete)]:
                    r_verb = req_fn(AUTH_URL)
                    assert r_verb.status in (404, 405), f"Unexpected {verb_name} status: {r_verb.status}"
                record_pass("API-09", "API", "Unsupported HTTP verbs (GET, PUT, DELETE) blocked (404/405).")

                burst_statuses = [
                    api_ctx.post(AUTH_URL, form={"username": f"burst_{i}", "password": "bad"}).status
                    for i in range(10)
                ]
                assert all(s < 500 for s in burst_statuses)
                record_pass("API-10", "API", "10-request rapid burst handled with zero 5xx server errors.")
            finally:
                api_ctx.dispose()

            # ==================================================================
            # SECTION J: FINAL WHITE-BOX RUNTIME HEALTH CHECK (WB-14)
            # ==================================================================
            assert len(page_errors) == 0, f"Uncaught JS page errors detected: {page_errors}"
            record_pass("WB-14", "White-Box", f"Zero uncaught JS runtime exceptions (console errors={len(console_errors)}).")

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
            f"<td><span class='cat-pill'>{html.escape(s.get('category', 'General'))}</span></td>"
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
            f"<table><thead><tr><th>Test ID</th><th>Category</th><th>Status</th><th>Details</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table></div>"
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Enterprise 100+ Cross-Browser QA & Security Report</title>
<style>
  body {{ font-family: Arial, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px; }}
  .container {{ max-width: 1180px; margin: 0 auto; }}
  .summary {{ background: #fff; padding: 20px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,.1); margin-bottom: 20px; }}
  .badge {{ color: #fff; padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 700; }}
  .cat-pill {{ background: #e2e8f0; color: #1e293b; padding: 2px 8px; border-radius: 6px; font-size: 12px; font-weight: 600; }}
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
      <h1>Enterprise 100+ Cross-Browser Test Execution Report</h1>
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
