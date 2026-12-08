from playwright.sync_api import sync_playwright, expect

LOGIN_URL = "https://the-internet.herokuapp.com/login"
INVALID_USERNAME = "wrong_user"
INVALID_PASSWORD = "WrongPassword123!"


def test_invalid_login_not_allowed() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=300)
        context = browser.new_context()
        page = context.new_page()

        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded")

            # Enter wrong username and wrong password
            page.get_by_label("Username").fill(INVALID_USERNAME)
            page.get_by_label("Password").fill(INVALID_PASSWORD)
            page.get_by_role("button", name="Login").click()

            # 1. Confirm user was NOT redirected to /secure
            expect(page).to_have_url(LOGIN_URL)

            # 2. Confirm login form is still visible (access not allowed)
            expect(page.get_by_role("button", name="Login")).to_be_visible()

            # 3. Confirm rejection banner is shown
            flash_banner = page.locator("#flash")
            expect(flash_banner).to_be_visible()
            expect(flash_banner).to_contain_text("Your username is invalid!")

            print("TEST PASSED: Invalid credentials were blocked as expected.")

        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    test_invalid_login_not_allowed()