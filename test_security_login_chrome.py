from playwright.sync_api import sync_playwright, expect

BASE_URL = "https://the-internet.herokuapp.com"
LOGIN_URL = f"{BASE_URL}/login"
SECURE_URL = f"{BASE_URL}/secure"

VALID_USERNAME = "tomsmith"
VALID_PASSWORD = "SuperSecretPassword!"
XSS_PROBE = "<script>window.__xssTriggered = true;</script>"


def run_security_checks() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=250)
        context = browser.new_context()
        page = context.new_page()

        try:
            # 1. Verify password input is masked
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            password_input = page.get_by_label("Password")
            expect(password_input).to_have_attribute("type", "password")
            print("[PASS] Password input field is masked (type='password').")

            # 2. Verify unauthenticated direct access to /secure is blocked
            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            expect(page.locator("#flash")).to_contain_text("You must login to view the secure area!")
            print("[PASS] Unauthenticated access to /secure redirected to /login.")

            # 3. Verify script/HTML-like input is not executed or rendered as a live <script> tag
            page.get_by_label("Username").fill(XSS_PROBE)
            page.get_by_label("Password").fill("DummyPass123!")
            page.get_by_role("button", name="Login").click()

            xss_executed = page.evaluate("Boolean(window.__xssTriggered)")
            injected_script_count = page.locator("form script, #flash script").count()
            assert not xss_executed, "XSS payload executed in page context!"
            assert injected_script_count == 0, "Raw <script> tag was injected into login/flash DOM!"
            print("[PASS] Script probe did not execute or inject a live <script> element.")

            # 4. Log in with valid credentials, log out, and verify /secure cannot be re-entered
            page.get_by_label("Username").fill(VALID_USERNAME)
            page.get_by_label("Password").fill(VALID_PASSWORD)
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)

            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)
            expect(page.locator("#flash")).to_contain_text("You logged out of the secure area!")

            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            print("[PASS] Session terminated after logout; /secure blocked on revisit.")

            print("\nALL SECURITY CHECKS PASSED.")

        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    run_security_checks()