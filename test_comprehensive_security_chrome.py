from playwright.sync_api import sync_playwright, expect

BASE_URL = "https://the-internet.herokuapp.com"
LOGIN_URL = f"{BASE_URL}/login"
SECURE_URL = f"{BASE_URL}/secure"

VALID_USER = "tomsmith"
VALID_PASS = "SuperSecretPassword!"
UNKNOWN_USER = "nonexistent_user_98765"

ADVERSARIAL_INPUTS = [
    ("<script>window.__xssTriggered = true;</script>", "xss"),
    ("' OR '1'='1' -- ", "sqli"),
    ("admin' UNION SELECT NULL, NULL --", "sqli"),
]


def run_security_suite() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=200)
        context = browser.new_context()
        page = context.new_page()

        try:
            # 1. Inspect main login response headers & transport security
            response = page.goto(LOGIN_URL, wait_until="domcontentloaded")
            assert page.url.startswith("https://"), "Login page is not served over HTTPS!"
            headers = {k.lower(): v for k, v in (response.headers.items() if response else [])}
            print("[INFO] X-Content-Type-Options:", headers.get("x-content-type-options", "<missing>"))
            print("[INFO] X-Frame-Options:", headers.get("x-frame-options", "<missing>"))
            print("[INFO] Content-Security-Policy:", headers.get("content-security-policy", "<missing>"))

            # 2. Check password masking attribute
            expect(page.get_by_label("Password")).to_have_attribute("type", "password")
            print("[PASS] Password field uses type='password'.")

            # 3. Forced browsing / unauthenticated access to protected route
            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            print("[PASS] Direct unauthenticated access to /secure blocked.")

            # 4. Adversarial payloads (XSS & SQLi-style strings) + error leak check
            for payload, kind in ADVERSARIAL_INPUTS:
                page.goto(LOGIN_URL, wait_until="domcontentloaded")
                page.get_by_label("Username").fill(payload)
                page.get_by_label("Password").fill("AnyPassword123!")
                page.get_by_role("button", name="Login").click()

                expect(page).to_have_url(LOGIN_URL)
                xss_ran = page.evaluate("Boolean(window.__xssTriggered)")
                injected_scripts = page.locator("form script, #flash script").count()
                body_lower = page.locator("body").inner_text().lower()

                assert not xss_ran, f"XSS executed for payload: {payload}"
                assert injected_scripts == 0, f"Script tag injected for payload: {payload}"
                for db_leak in ["sql syntax", "sqlite", "postgresql", "mysql", "ora-", "traceback"]:
                    assert db_leak not in body_lower, f"Possible DB/stack leak '{db_leak}' for {payload}"

                print(f"[PASS] {kind.upper()} probe rejected safely without execution or DB leak.")

            # 5. Username enumeration check (unknown user vs valid user + wrong password)
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            page.get_by_label("Username").fill(UNKNOWN_USER)
            page.get_by_label("Password").fill("WrongPass123!")
            page.get_by_role("button", name="Login").click()
            msg_unknown_user = page.locator("#flash").inner_text().strip()

            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill("WrongPass123!")
            page.get_by_role("button", name="Login").click()
            msg_valid_user_wrong_pass = page.locator("#flash").inner_text().strip()

            if msg_unknown_user == msg_valid_user_wrong_pass:
                print("[PASS] Generic error returned for both unknown and known user.")
            else:
                print(
                    "[FINDING] Different error messages may allow username enumeration:\n"
                    f"  Unknown user: {msg_unknown_user}\n"
                    f"  Known user (bad pass): {msg_valid_user_wrong_pass}"
                )

            # 6. Rate-limit / repeated failed login observation
            statuses_or_msgs = []
            for _ in range(5):
                page.get_by_label("Username").fill(VALID_USER)
                page.get_by_label("Password").fill("WrongPass123!")
                with page.expect_response(lambda r: "/authenticate" in r.url or r.url == LOGIN_URL) as resp_info:
                    page.get_by_role("button", name="Login").click()
                statuses_or_msgs.append((resp_info.value.status, page.locator("#flash").inner_text().strip()))
            print("[INFO] Observed 5 rapid failed login responses:", statuses_or_msgs)

            # 7. Valid login, cookie inspection, logout, and post-logout session check
            page.get_by_label("Username").fill(VALID_USER)
            page.get_by_label("Password").fill(VALID_PASS)
            page.get_by_role("button", name="Login").click()
            expect(page).to_have_url(SECURE_URL)

            cookies = context.cookies()
            print(f"[INFO] Active cookies after login ({len(cookies)}):")
            for c in cookies:
                print(
                    f"  - {c['name']}: httpOnly={c.get('httpOnly')}, "
                    f"secure={c.get('secure')}, sameSite={c.get('sameSite')}"
                )

            page.get_by_role("link", name="Logout").click()
            expect(page).to_have_url(LOGIN_URL)

            page.goto(SECURE_URL, wait_until="domcontentloaded")
            expect(page).to_have_url(LOGIN_URL)
            print("[PASS] Post-logout revisit to /secure blocked.")

            print("\nCOMPREHENSIVE SECURITY CHECKS COMPLETED.")

        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    run_security_suite()
