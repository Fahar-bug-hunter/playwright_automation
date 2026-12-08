import csv
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

LOGIN_URL = "https://the-internet.herokuapp.com/login"
SECURE_URL = "https://the-internet.herokuapp.com/secure"
CSV_PATH = Path("login_test_data.csv")


def run_csv_tests() -> None:
    if not CSV_PATH.exists():
        raise FileNotFoundError(f"Missing test data file: {CSV_PATH.resolve()}")

    with CSV_PATH.open(mode="r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    passed = 0
    failed = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=150)
        context = browser.new_context()
        page = context.new_page()

        try:
            for row in rows:
                case_id = row["case_id"].strip()
                case_type = row["case_type"].strip()
                username = row["username"]
                password = row["password"]
                expected_outcome = row["expected_outcome"].strip()
                expected_message = row["expected_message"].strip()

                try:
                    page.goto(LOGIN_URL, wait_until="domcontentloaded")
                    page.get_by_label("Username").fill(username)
                    page.get_by_label("Password").fill(password)
                    page.get_by_role("button", name="Login").click()

                    if expected_outcome == "authenticated":
                        expect(page).to_have_url(SECURE_URL)
                        expect(page.locator("#flash")).to_contain_text(expected_message)
                        # Log out so the next row starts cleanly from /login
                        page.get_by_role("link", name="Logout").click()
                        expect(page).to_have_url(LOGIN_URL)
                    elif expected_outcome == "rejected":
                        expect(page).to_have_url(LOGIN_URL)
                        expect(page.locator("#flash")).to_contain_text(expected_message)
                        if case_type == "security":
                            assert not page.evaluate("Boolean(window.__xss)"), "XSS executed!"
                            assert page.locator("form script, #flash script").count() == 0
                    else:
                        raise ValueError(f"Unknown expected_outcome: {expected_outcome}")

                    print(f"[PASS] {case_id} ({case_type})")
                    passed += 1

                except AssertionError as exc:
                    print(f"[FAIL] {case_id} ({case_type}) -> {exc}")
                    failed += 1

        finally:
            context.close()
            browser.close()

    print(f"\nCSV Summary: {passed} passed, {failed} failed, {len(rows)} total.")
    if failed > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    run_csv_tests()