# test_extractor.py
import asyncio
import aiohttp
from pathlib import Path

import os
os.environ["REDDIT_USERNAME"] = "ryyyutku"
os.environ["REDDIT_PASSWORD"] = "9YZ2.:75bY-wQXH"



from reddrix import Reddrix
import pytesseract
from PIL import Image

# --- Config: keep it small for testing ---
SUBREDDITS = ["webscraping"]         # tiny subreddit, low traffic = predictable
SORT = "new"                          # latest posts, as you wanted
MAX_RESULTS = 5
IMAGE_DIR = Path("data/images")
IMAGE_DIR.mkdir(parents=True, exist_ok=True)


def extract_image_urls(item: dict) -> list[str]:
    """Full-resolution image URLs, based on postType. Not thumbnails."""
    post_type = item.get("postType")
    urls: list[str] = []

    if post_type == "image":
        # For image posts, externalUrl IS the full-res i.redd.it URL
        if item.get("externalUrl"):
            urls.append(item["externalUrl"])
    elif post_type == "gallery":
        urls.extend(item.get("galleryImagesUrls") or [])
    # text / link / video / poll / crosspost → no direct image for our purpose

    return [u for u in urls if u and u.startswith("http")]


async def download_image(session: aiohttp.ClientSession, url: str, out_path: Path) -> Path | None:
    async with session.get(url) as r:
        if r.status == 200:
            out_path.write_bytes(await r.read())
            return out_path
        print(f"  [download failed {r.status}] {url}")
        return None


def ocr(image_path: Path) -> str:
    try:
        text = pytesseract.image_to_string(Image.open(image_path))
        return text.strip()
    except Exception as e:
        return f"[OCR error: {e}]"


async def main():
    seen_raw_keys = False

    async with Reddrix(
        mode="standard",
        subreddit_urls=[f"https://www.reddit.com/r/{s}" for s in SUBREDDITS],
        sort=SORT,
        include_comments=False,
        max_results=MAX_RESULTS,
        max_posts_per_collection=MAX_RESULTS,
        verbose=True,
    ) as reddrix:

        # ONE shared session for the whole run, not per post
        async with aiohttp.ClientSession() as session:

            async for item in reddrix.get_items():
                # Filter: get_items() can yield comments too
                if item.get("submissionType") != "post":
                    continue

                # PHASE 1: print raw keys ONCE so you can verify the schema
                if not seen_raw_keys:
                    print("\n" + "=" * 60)
                    print("RAW KEYS (verify these against the docs!):")
                    print(sorted(item.keys()))
                    print("=" * 60 + "\n")
                    seen_raw_keys = True

                # PHASE 2: pull the fields you asked for
                post_id   = item.get("submissionId")
                title     = item.get("title")           # always present
                body      = item.get("bodyText")        # description; may be None
                submitted = item.get("submittedAt")     # ISO string, UTC
                post_type = item.get("postType")
                image_urls = extract_image_urls(item)

                print(f"\n--- {post_id}  [{post_type}] ---")
                print(f"  Title:     {title}")
                print(f"  Body:      {body!r}")
                print(f"  Submitted: {submitted}")
                print(f"  Images:    {image_urls}")

                # PHASE 3: download
                for i, url in enumerate(image_urls):
                    out = IMAGE_DIR / f"{post_id}_{i}.jpg"
                    saved = await download_image(session, url, out)
                    if not saved:
                        continue
                    print(f"  Saved:     {saved}")

                    # PHASE 4: OCR
                    text = ocr(saved)
                    if text:
                        preview = text[:200].replace("\n", " ")
                        print(f"  OCR:       {preview}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"\nFULL ERROR: {type(e).__name__}: {e}")