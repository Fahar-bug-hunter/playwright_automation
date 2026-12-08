from playwright.sync_api import sync_playwright, expect

LOGIN_URL = "https://the-internet.herokuapp.com/login"
USERNAME = "tomsmith"
PASSWORD = "SuperSecretPassword!"

def automate_login() -> None:
    with sync_playwright() as p:
        # Use channel="chrome" to launch your installed Google Chrome browser
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=300)
        context = browser.new_context()
        page = context.new_page()

        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded")

            # Locate fields by label or id/css and fill them (Playwright auto-waits)
            page.get_by_label("Username").fill(USERNAME)
            page.get_by_label("Password").fill(PASSWORD)

            # Click the Login button
            page.get_by_role("button", name="Login").click()

            # Verify successful login message on the secure area page
            flash_banner = page.locator("#flash")
            expect(flash_banner).to_contain_text("You logged into a secure area!")
            print("Login succeeded:", flash_banner.inner_text().strip())

        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    automate_login()
