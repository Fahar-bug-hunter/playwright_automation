from playwright.sync_api import sync_playwright

#with sync_playwright() as p:

    # browser = p.chromium.launch(headless=False)
    
    
    # ==============================================================================
# BROWSER LAUNCHER & SCREENSHOT HELPER
# ==============================================================================
       
def _launch_browser(p, browser_name: str):
    name = browser_name.lower()
    if name == "chrome": 
        #if name == "chrome":
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=25)
        page = browser.new_page()
    if name == "firefox":
        browser = p.firefox.launch(headless=False, slow_mo=25)
        page = browser.new_page()
    if name == "edge":
        browser = p.chromium.launch(channel="msedge", headless=False, slow_mo=25)
        page = browser.new_page()
        raise ValueError(f"Unsupported browser: {browser_name}")
        page.goto("https://www.facebook.com/")
        page.get_by_label("email address or mobile number").fill("")
        page.get_by_label("Password").fill("")
        page.get_by_role("button", name ="Login").click()
        print("Page Tile", page.title())
         
        page.screenshot(path = "facebook.png")
        page.wait_for_timeout(3000000)

    browser.close()
         
         
if __name__ == "__main__":
        
    with sync_playwright() as p:
          for target in ("chrome", "firefox", "edge"):
           
            _launch_browser(p,target)
        #page.wait_for_timeout(3000)
            

