from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    Browser = p.chromium.launch (headless=False)
    page = Browser.new_page()

    page.goto("https://the-internet.herokuapp.com/login")
    page.get_by_label("Username").fill("tomsmith")
    page.get_by_label("Password").fill("SuperSecretPassword!")
    page.get_by_role("button", name="Login").click()
    print("Page Title", page.title())
    page.screenshot(path ="website.png")
    #expect(page).to_have_url(re.compile(r".*secure"))
    #expect(page.locator("#flash")).to_contain_text("You logged into a secure area!" )
    page.wait_for_timeout(3000)

    Browser.close()