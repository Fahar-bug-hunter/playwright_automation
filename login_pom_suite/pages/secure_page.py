from playwright.sync_api import Page, Locator, expect


class SecurePage:
    URL = "https://the-internet.herokuapp.com/secure"

    def __init__(self, page: Page) -> None:
        self.page = page
        self.flash_banner: Locator = page.locator("#flash")
        self.logout_link: Locator = page.get_by_role("link", name="Logout")

    def expect_loaded(self, expected_message: str = "You logged into a secure area!") -> None:
        expect(self.page).to_have_url(self.URL)
        expect(self.flash_banner).to_contain_text(expected_message)
        expect(self.logout_link).to_be_visible()

    def logout(self) -> None:
        self.logout_link.click()