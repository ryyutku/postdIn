from reddrix import Reddrix
import asyncio

async def main():
    async with Reddrix(
        mode="standard",
        subreddit_urls=["https://www.reddit.com/r/SmallModel"],
        sort="new",
        post_urls=[],
        profile_urls=[],
        include_comments=True,
        max_results=500,
        verbose=True
    ) as reddrix:
        async for item in reddrix.get_items():
            # item is a Python dictionary with 24 keys.
            print(reddrix.results_count, item["submissionType"], item["submissionUrl"])

if __name__ == "__main__":
    asyncio.run(main())