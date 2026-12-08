from playwright.sync_api import Page, Locator, expect


class LoginPage:
    URL = "https://the-internet.herokuapp.com/login"

    def __init__(self, page: Page) -> None:
        self.page = page
        self.username_input: Locator = page.get_by_label("Username")
        self.password_input: Locator = page.get_by_label("Password")
        self.login_button: Locator = page.get_by_role("button", name="Login")
        self.flash_banner: Locator = page.locator("#flash")

    def open(self) -> "LoginPage":
        self.page.goto(self.URL, wait_until="domcontentloaded")
        return self

    def login(self, username: str, password: str, submit_with_enter: bool = False) -> None:
        self.username_input.fill(username)
        self.password_input.fill(password)
        if submit_with_enter:
            self.password_input.press("Enter")
        else:
            self.login_button.click()

    def get_flash_text(self) -> str:
        expect(self.flash_banner).to_be_visible()
        return self.flash_banner.inner_text().strip()

    def expect_stayed_on_login(self, expected_message: str) -> None:
        expect(self.page).to_have_url(self.URL)
        expect(self.login_button).to_be_visible()
        expect(self.flash_banner).to_contain_text(expected_message)

    def has_script_execution(self, flag_name: str = "__xssTriggered") -> bool:
        executed = bool(self.page.evaluate(f"Boolean(window.{flag_name})"))
        injected_scripts = self.page.locator("form script, #flash script").count()
        return executed or injected_scripts > 0