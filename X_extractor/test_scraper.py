"""
Stage 1: fetch the latest posts from one X account and inspect raw fields.
No media, no normalization, no Pydantic.
"""

from Scweet import Scweet

# --- CONFIG ---
AUTH_TOKEN = "a99b46728848b6b5056625c1b52c5375928c304f"
HANDLE = "OpenAI"          # account to test
LIMIT = 3                   # keep tiny; we are inspecting structure

def dump(label: str, post: dict):
    """Print every key so nothing hides."""
    print(f"\n{'='*60}")
    print(f"{label} | keys: {list(post.keys())}")
    print(f"{'='*60}")
    for key, value in post.items():
        s = str(value)
        print(f"  {key:24s} = {s[:120]}{'...' if len(s) > 120 else ''}")
    print(f"{'='*60}\n")

def main():
    # First run: pass auth_token. Later runs can use Scweet() from state.
    s = Scweet(auth_token=AUTH_TOKEN)

    # get_profile_tweets accepts a LIST of handles.
    posts = s.get_profile_tweets([HANDLE], limit=LIMIT)

    print(f"Fetched {len(posts)} posts from @{HANDLE}\n")

    for i, post in enumerate(posts):
        dump(f"PROFILE result {i+1}", post)

if __name__ == "__main__":
    main()