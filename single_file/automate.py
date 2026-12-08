from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError


def run_automation(url: str = "https://example.com", screenshot_path: str = "page.png") -> None:
    with sync_playwright() as p:
        # Set headless=False to watch the browser window open on screen
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        # Optional: set a default timeout (in milliseconds) for actions/navigation
        page.set_default_timeout(15000)

        try:
            print(f"Navigating to {url}...")
            page.goto(url, wait_until="domcontentloaded")

            title = page.title()
            print(f"Page title: {title}")

            # Example interaction: click a link if present
            more_info = page.get_by_role("link", name="More information")
            if more_info.count() > 0:
                more_info.first.click()
                page.wait_for_load_state("domcontentloaded")
                print(f"Navigated to: {page.url}")

            # Capture a screenshot of the current page
            page.screenshot(path=screenshot_path, full_page=True)
            print(f"Saved screenshot to {screenshot_path}")

        except PlaywrightTimeoutError as exc:
            print(f"Timed out waiting for page or element: {exc}")
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    run_automation()
