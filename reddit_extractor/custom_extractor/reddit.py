import asyncio

from playwright.async_api import Playwright, async_playwright
from playwright_captcha import CaptchaType, ClickSolver, FrameworkType


async def run(playwright: Playwright):
    chromium = playwright.chromium
    browser = await chromium.launch(headless=False)
    page = await browser.new_page()

    # Solver must wrap the navigation, not follow it.
    async with ClickSolver(
        framework=FrameworkType.PLAYWRIGHT,
        page=page,
        max_attempts=5,
        attempt_delay=3,
    ) as solver:
        await page.goto("https://www.reddit.com/")

        # Give the challenge a moment to render
        await page.wait_for_timeout(3000)

        # <-- CAPTCHA SOLVER GOES HERE -->
        try:
            await solver.solve_captcha(
                captcha_container=page,
                captcha_type=CaptchaType.RECAPTCHA_V2,
            )
            print("[captcha] solve_captcha returned")
        except Exception as e:
            print(f"[captcha] ClickSolver failed: {type(e).__name__}: {e}")

        # Inspect what happened
        await page.wait_for_timeout(5000)
        print("URL after attempt:", page.url)
        print("Title:", await page.title())

        await page.screenshot(path="data/after_captcha.png")
        await browser.close()


async def main():
    async with async_playwright() as playwright:
        await run(playwright)


if __name__ == "__main__":
    asyncio.run(main())