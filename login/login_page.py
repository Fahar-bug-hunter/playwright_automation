import re
from playwright.sync_api import expect, sync_playwright


def run_login() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        page.goto("https://the-internet.herokuapp.com/login")
        page.get_by_label("Username").fill("tomsmith")
        page.get_by_label("Password").fill("SuperSecretPassword!")
        page.get_by_role("button", name="Login").click()

        expect(page).to_have_url(re.compile(r".*secure"))
        expect(page.locator("#flash")).to_contain_text(
            "You logged into a secure area!"
        )
        page.wait_for_timeout(3000)
        browser.close()
        

if __name__ == "__main__":
    run_login()