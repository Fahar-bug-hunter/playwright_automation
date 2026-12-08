from playwright.sync_api import Page
from pages import LoginPage, SecurePage

VALID_USER = "tomsmith"
VALID_PASS = "SuperSecretPassword!"


def test_pos_valid_login_and_logout(login_page: LoginPage, secure_page: SecurePage) -> None:
    login_page.open().login(VALID_USER, VALID_PASS, submit_with_enter=True)
    secure_page.expect_loaded("You logged into a secure area!")
    secure_page.logout()
    login_page.expect_stayed_on_login("You logged out of the secure area!")


def test_neg_wrong_password(login_page: LoginPage) -> None:
    login_page.open().login(VALID_USER, "WrongPassword123!")
    login_page.expect_stayed_on_login("Your password is invalid!")


def test_neg_invalid_username(login_page: LoginPage) -> None:
    login_page.open().login("nonexistent_user_999", "AnyPassword123!")
    login_page.expect_stayed_on_login("Your username is invalid!")


def test_sec_direct_access_to_secure_blocked(chrome_page: Page, login_page: LoginPage) -> None:
    chrome_page.goto(SecurePage.URL, wait_until="domcontentloaded")
    login_page.expect_stayed_on_login("You must login to view the secure area!")


def test_sec_xss_payload_does_not_execute(login_page: LoginPage) -> None:
    login_page.open().login("<script>window.__xssTriggered = true;</script>", "TestPass123!")
    login_page.expect_stayed_on_login("Your username is invalid!")
    assert not login_page.has_script_execution(), "XSS payload executed or injected script tag!"