from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import time
from playwright.sync_api import sync_playwright, expect

BASE_URL = "https://the-internet.herokuapp.com"
LOGIN_URL = f"{BASE_URL}/login"
SECURE_URL = f"{BASE_URL}/secure"
AUTH_URL = f"{BASE_URL}/authenticate"

VALID_USER = "tomsmith"
VALID_PASS = "SuperSecretPassword!"

_PRINT_LOCK = threading.Lock()


def log(browser_name: str, message: str) -> None:
    with _PRINT_LOCK:
        print(f"[{browser_name}] {message}")


def _launch_browser(p, browser_name: str):
    name = browser_name.lower()
    if name == "chrome":
        # Uses installed Google Chrome; remove channel="chrome" to use Playwright Chromium instead
        return p.chromium.launch(channel="chrome", headless=False, slow_mo=150)
    if name == "firefox":
        return p.firefox.launch(headless=False, slow_mo=150)
    if name == "edge":
        # Uses installed Microsoft Edge
        return p.chromium.launch(channel="msedge", headless=False, slow_mo=150)
    raise ValueError(f"Unsupported browser: {browser_name}")


def run_all_checks(browser_name: str = "Chrome") -> str:
    with sync_playwright() as p:
        browser = _launch_browser(p, browser_name)
        context = browser.new_context()
        page = context.new_page()

        try:
            # --- POSITIVE & PERFORMANCE (Single-User Latency) ---
            t0 = time.perf_counter()
            resp_login_page = page.goto(LOGIN_URL, wait_until="domcontentloaded")
            load_ms = (time.perf_counter() - t0) * 1000
            assert resp_login_page and resp_login_page.status == 200
            log(browser_name, f"[PASS][PERF-01] GET /login status=200 in {load_ms:.1f} ms")

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)

            t1 = time.perf_counter()
            page.get_by_label("Password").press("Enter")  # POS-02: Enter key submit
            expect(page).to_have_url(SECURE_URL)
            login_ms = (time.perf_counter() - t1) * 1000
            expect(page.locator("#flash")).to_contain_text("You logged into a secure area!")
            log(browser_name, f"[PASS][POS-01/02/PERF-02] Valid login via Enter succeeded in {login_ms:.1f} ms")

            # POS-04: Logout
            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            expect(page.locator("#flash")).to_contain_text("You logged out of the secure area!")
            log(browser_name, "[PASS][POS-04] Logout succeeded.")

            # --- NEGATIVE ---
            for label, u, p_val, expected_msg in [
                ("NEG-01 empty creds", "", "", "Your username is invalid!"),
                ("NEG-02 wrong pass", VALID_USER, "WrongPass!", "Your password is invalid!"),
                ("NEG-03 unknown user", "unknown_user_xyz", "AnyPass123!", "Your username is invalid!"),
                ("NEG-04 case mismatch", VALID_USER, VALID_PASS.lower(), "Your password is invalid!"),
            ]:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(u)
                page.get_by_label("Password").fill(p_val)
                page.get_by_role("button", name="Login").click()
                expect(page).to_have_url(LOGIN_URL)
                expect(page.locator("#flash")).to_contain_text(expected_msg)
                log(browser_name, f"[PASS][{label}] Blocked as expected.")

            # --- BLACK-BOX (Boundary length + viewport check) ---
            long_str = "u" * 1000
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_label("Username").fill(long_str)
            page.get_by_label("Password").fill("p" * 1000)
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(LOGIN_URL)
            expect(page.get_by_role("button", name="Login")).to_be_visible()
            page.set_viewport_size({"width": 1280, "height": 800})
            log(browser_name, "[PASS][BB-01/03] 1000-char boundary input & mobile viewport handled cleanly.")

            # --- SECURITY ---
            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            log(browser_name, "[PASS][SEC-06] Forced browsing to /secure blocked.")

            for payload in ["<script>window.__xss=1;</script>", "' OR '1'='1' -- "]:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(payload)
                page.get_by_label("Password").fill("Test1234!")
                page.get_by_role("button", name="Login").click()
                assert not page.evaluate("Boolean(window.__xss)"), f"XSS triggered: {payload}"
                assert page.locator("form script, #flash script").count() == 0
            log(browser_name, "[PASS][SEC-01/02] XSS & SQLi-style strings did not execute or inject scripts.")

            # --- API (Using Playwright's request context) ---
            api_ctx = p.request.new_context()
            try:
                api_bad = api_ctx.post(
                    AUTH_URL,
                    form={"username": "bad_user", "password": "bad_password"},
                )
                assert api_bad.status in (200, 302, 401), f"Unexpected API status: {api_bad.status}"
                assert "Your username is invalid!" in api_bad.text()
                log(browser_name, f"[PASS][API-02] Invalid POST /authenticate returned status={api_bad.status}.")

                api_ok = api_ctx.post(
                    AUTH_URL,
                    form={"username": VALID_USER, "password": VALID_PASS},
                )
                assert api_ok.status in (200, 302), f"Unexpected valid POST status: {api_ok.status}"
                assert "You logged into a secure area!" in api_ok.text()
                log(browser_name, f"[PASS][API-01] Valid POST /authenticate returned status={api_ok.status}.")
            finally:
                api_ctx.dispose()

            log(browser_name, "ALL AUTOMATED UI & API CHECKS COMPLETED.")
            return browser_name

        finally:
            context.close()
            browser.close()


def run_parallel_browsers(browsers: list[str] | None = None) -> None:
    target_browsers = browsers or ["Chrome", "Firefox", "Edge"]
    failures: list[tuple[str, Exception]] = []

    with ThreadPoolExecutor(max_workers=len(target_browsers)) as executor:
        future_to_browser = {
            executor.submit(run_all_checks, name): name for name in target_browsers
        }
        for future in as_completed(future_to_browser):
            name = future_to_browser[future]
            try:
                future.result()
            except Exception as exc:
                failures.append((name, exc))
                log(name, f"[FAIL] Execution failed: {exc}")

    print("\n=== PARALLEL SUITE SUMMARY ===")
    for name in target_browsers:
        status = "FAILED" if any(b == name for b, _ in failures) else "PASSED"
        print(f"- {name}: {status}")

    if failures:
        raise RuntimeError(f"Suite failed on: {', '.join(b for b, _ in failures)}")


if __name__ == "__main__":
    run_parallel_browsers(["Chrome", "Firefox", "Edge"])