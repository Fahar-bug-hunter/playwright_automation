from playwright.sync_api import sync_playwright


def _launch_browser(p, browser_name: str):
    name = browser_name.strip().lower()
    if name == "chrome":
        return p.chromium.launch(channel="chrome", headless=False, slow_mo=25)
    if name == "firefox":
        return p.firefox.launch(headless=False, slow_mo=25)
    if name == "edge":
        return p.chromium.launch(channel="msedge", headless=False, slow_mo=25)
    raise ValueError(f"Unsupported browser: {browser_name}")


def run_login(browser_name: str = "chrome"):
    with sync_playwright() as p:
        browser = _launch_browser(p, browser_name)
        page = browser.new_page()
        page.goto("https://www.facebook.com/")
        page.get_by_label("Email address or mobile number").fill("")
        page.get_by_label("Password").fill("")
        page.get_by_role("button", name="Log in").click()
        print("Page Title:", page.title())
        page.screenshot(path="facebook.png")
        page.wait_for_timeout(3000)
        browser.close()


if __name__ == "__main__":
    for target in ("chrome", "firefox", "edge"):
        run_login(target)