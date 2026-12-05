import asyncio
import json
from pathlib import Path

from redd import AsyncRedd, Category

SUBREDDIT = "SmallModel"
LIMIT = 25
OUTPUT = Path("data/redd_hot_smallmodel.json")
OUTPUT.parent.mkdir(parents=True, exist_ok=True)


async def main():
    async with AsyncRedd() as r:
        # 1. Fetch the hot listing
        posts = await r.get_subreddit_posts(
            SUBREDDIT,
            limit=LIMIT,
            category=Category.HOT,   # hot posts
        )

        results = []
        for post in posts:
            # 2. Fetch full details for each post to get its URL / media
            detail = await r.get_post(post.permalink)

            # For image posts, detail.url is the full-resolution image URL
            # For text posts, it is the Reddit permalink
            image_url = detail.url if detail.url and detail.url.startswith("http") else None

            results.append({
                "id": post.permalink.rstrip("/").split("/")[-2],  # post id from permalink
                "title": post.title,
                "author": post.author,
                "description": detail.body,          # selftext; empty string if none
                "score": post.score,
                "num_comments": post.num_comments,
                "created_utc": post.created_utc.isoformat(),
                "permalink": f"https://www.reddit.com{post.permalink}",
                "image_url": image_url,
            })

            print(f"[{post.score:>5}] {post.title}")
            if image_url:
                print(f"         image: {image_url}")

        OUTPUT.write_text(json.dumps(results, indent=2, default=str))
        print(f"\nSaved {len(results)} posts to {OUTPUT}")


if __name__ == "__main__":
    asyncio.run(main())