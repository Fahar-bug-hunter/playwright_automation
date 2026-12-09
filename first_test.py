from playwright.sync_api import sync_playwright

def main():
        with sync_playwright() as p:
        # Launch Chromium with the browser window visible
                browser = p.chromium.launch(headless=False)
                page = browser.new_page()

                # Navigate to a website
                page.goto("https://example.com")

                # Print the page title in the terminal
                print("Page Title:", page.title())

                # Take a screenshot and save it in your project folder
                page.screenshot(path="example.png")

                # Pause briefly so you can see the open browser, then close
                page.wait_for_timeout(3000)
                browser.close()

if __name__ == "__main__":
    main()