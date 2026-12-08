from playwright.sync_api import sync_playwright

with sync_playwright() as p :
    browser = p.chromium.launch (headless = False)
    page = browser.new_page()
    page.goto("https://the-internet.herokuapp.com/login")
    page.get_by_label("Username").fill("tomsmith")
    page.get_by_label("Password").fill("SuperSecretPassword!")
    page.get_by_role("button" , name = "Login").click()
    print("Page Title", page.title())
    page.screenshot(path = "example.png")
    page.wait_for_timeout(3000)
    browser.close()