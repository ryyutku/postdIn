import asyncio
from x_scraper import scrape_accounts
from playwright.async_api import async_playwright
import requests
import os

# --- CONFIGURATION ---
TARGET_ACCOUNT = "OpenAI"  # Replace with the account you want to test
POSTS_TO_CHECK = 1          # How many recent posts to check for an image
IMAGE_DOWNLOAD_DIR = "downloaded_images"
# ---------------------

async def extract_image_url(tweet_url: str) -> str | None:
    """
    Uses Playwright to visit a tweet page and extract the first image URL.
    """
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(tweet_url, wait_until="domcontentloaded", timeout=30000)
            # Wait for images to load. X often uses pbs.twimg.com for media.
            await page.wait_for_timeout(2000) 
            
            # Find image elements and filter for the media domain
            img_elements = await page.query_selector_all("img")
            for img in img_elements:
                src = await img.get_attribute("src")
                if src and "pbs.twimg.com/media" in src:
                    print(f"  -> Found image URL: {src[:80]}...")
                    return src
            return None
        except Exception as e:
            print(f"  -> Error extracting image: {e}")
            return None
        finally:
            await browser.close()

def download_image(image_url: str, filename: str):
    """Downloads an image from a URL and saves it locally."""
    os.makedirs(IMAGE_DOWNLOAD_DIR, exist_ok=True)
    filepath = os.path.join(IMAGE_DOWNLOAD_DIR, filename)
    try:
        response = requests.get(image_url, stream=True, timeout=10)
        response.raise_for_status()
        with open(filepath, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        print(f"  -> Image successfully downloaded to: {filepath}")
    except Exception as e:
        print(f"  -> Failed to download image: {e}")

async def main():
    print(f"🚀 Starting test scrape for @{TARGET_ACCOUNT}...")
    
    # --- FIX: Run the synchronous scrape_accounts in a separate thread ---
    # This prevents the "asyncio.run() cannot be called from a running event loop" error.
    posts = await asyncio.to_thread(
        scrape_accounts, 
        [TARGET_ACCOUNT], 
        hours_lookback=24
    )
    # ---------------------------------------------------------------------

    if not posts:
        print("No posts found in the last 24 hours. Try a different account or increase the lookback window.")
        return

    print(f"\n✅ Scraped {len(posts)} post(s). Analyzing the latest one...\n")
    
    for post in posts[:POSTS_TO_CHECK]:
        print("=" * 50)
        print(f"👤 Username: @{post['username']}")
        print(f"📅 Posted At: {post['posted_at']}")
        print(f"📝 Content: {post['content'][:150]}...")
        print(f"❤️ Likes: {post['likes']} | 🔁 Retweets: {post['retweets']}")
        
        tweet_url = f"https://x.com/{post['username']}/status/{post['x_id']}"
        print(f"🔗 Tweet URL: {tweet_url}")

        print("\n🖼️  Attempting to extract image...")
        image_url = await extract_image_url(tweet_url)
        
        if image_url:
            filename = f"{post['username']}_{post['x_id']}.jpg"
            download_image(image_url, filename)
        else:
            print("  -> No image found in this post.")
        
        print("=" * 50)
        print("\n")
        break 

    
if __name__ == "__main__":
    asyncio.run(main())