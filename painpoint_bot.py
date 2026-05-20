"""
painpoint_bot.py
----------------
A read-mostly Reddit bot for r/painpointforsaas.

What it does:
  1. Scans a curated list of business/founder subreddits for posts matching
     pain-point keyword patterns (e.g., "I wish there was", "is there a tool",
     "why doesn't anyone", etc.).
  2. Filters results by minimum score and recency.
  3. Saves matches to a local CSV for manual review.
  4. Once per week, posts a curated digest of the top matches to
     r/painpointforsaas, with full credit and links back to the original posts.

What it does NOT do:
  - Does not vote, comment, or send messages.
  - Does not store user PII beyond what is publicly attached to posts.
  - Does not redistribute, resell, or share data with third parties.
  - Does not train ML/AI models on Reddit data.
  - Does not run faster than Reddit's rate limits allow.

Usage:
  Set credentials in a .env file (see .env.example), then:
    python painpoint_bot.py scan       # scan source subs, save to CSV
    python painpoint_bot.py digest     # post weekly digest from saved CSV
"""

import csv
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import praw
from dotenv import load_dotenv

# -------------------- Config --------------------

load_dotenv()

REDDIT = praw.Reddit(
    client_id=os.environ["REDDIT_CLIENT_ID"],
    client_secret=os.environ["REDDIT_CLIENT_SECRET"],
    username=os.environ["REDDIT_USERNAME"],
    password=os.environ["REDDIT_PASSWORD"],
    user_agent=f"painpointforsaas-digest/0.1 by u/{os.environ['REDDIT_USERNAME']}",
)

SOURCE_SUBREDDITS = [
    "SaaS",
    "Entrepreneur",
    "smallbusiness",
    "startups",
    "SideProject",
    "indiehackers",
]

TARGET_SUBREDDIT = "painpointforsaas"

# Keyword patterns that signal an unmet need / pain point.
PAIN_PATTERNS = [
    "i wish there was",
    "is there a tool",
    "is there an app",
    "is there a service",
    "why is there no",
    "why doesn't anyone",
    "i hate that",
    "i hate when",
    "frustrated with",
    "sick of",
    "would pay for",
    "i'd pay",
    "anyone know a tool",
    "alternative to",
]

MIN_SCORE = 5          # minimum upvotes to consider
LOOKBACK_DAYS = 7      # only consider posts from the last N days
MAX_PER_SUB = 50       # cap posts scanned per subreddit per run
CSV_PATH = Path("painpoints.csv")

# -------------------- Helpers --------------------

def matches_pain_pattern(text: str) -> str | None:
    """Return the first matching pattern, or None."""
    if not text:
        return None
    lowered = text.lower()
    for pattern in PAIN_PATTERNS:
        if pattern in lowered:
            return pattern
    return None


def is_recent(post, days: int) -> bool:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    created = datetime.fromtimestamp(post.created_utc, tz=timezone.utc)
    return created >= cutoff


# -------------------- Scan --------------------

def scan() -> None:
    """Scan source subreddits for pain-point posts; save matches to CSV."""
    print(f"Scanning {len(SOURCE_SUBREDDITS)} subreddits...")
    rows = []

    for sub_name in SOURCE_SUBREDDITS:
        print(f"  r/{sub_name}...", end=" ", flush=True)
        subreddit = REDDIT.subreddit(sub_name)
        count = 0

        for post in subreddit.new(limit=MAX_PER_SUB):
            if not is_recent(post, LOOKBACK_DAYS):
                continue
            if post.score < MIN_SCORE:
                continue
            if post.stickied:
                continue

            combined = f"{post.title}\n{post.selftext or ''}"
            matched = matches_pain_pattern(combined)
            if not matched:
                continue

            rows.append({
                "scanned_at": datetime.now(timezone.utc).isoformat(),
                "subreddit": sub_name,
                "title": post.title,
                "score": post.score,
                "num_comments": post.num_comments,
                "matched_pattern": matched,
                "url": f"https://reddit.com{post.permalink}",
                "created_utc": datetime.fromtimestamp(
                    post.created_utc, tz=timezone.utc
                ).isoformat(),
                "snippet": (post.selftext or "")[:300].replace("\n", " "),
            })
            count += 1
            # Polite pacing — well under rate limits.
            time.sleep(0.5)

        print(f"{count} matches")

    # Append to CSV (create with header if missing).
    write_header = not CSV_PATH.exists()
    with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [
            "scanned_at", "subreddit", "title", "score", "num_comments",
            "matched_pattern", "url", "created_utc", "snippet",
        ])
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow(row)

    print(f"\nSaved {len(rows)} matches to {CSV_PATH}")


# -------------------- Digest --------------------

def digest() -> None:
    """Post a weekly digest of top pain-point posts to r/painpointforsaas.

    Pulls from the CSV, picks the top 10 by score from the last 7 days,
    and assembles a credit-back post linking each one to its original.
    """
    if not CSV_PATH.exists():
        print(f"No data at {CSV_PATH}. Run `scan` first.")
        sys.exit(1)

    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    candidates = []
    with CSV_PATH.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            created = datetime.fromisoformat(row["created_utc"])
            if created < cutoff:
                continue
            row["score"] = int(row["score"])
            candidates.append(row)

    # Dedupe by URL, keep highest-score copy.
    seen = {}
    for row in candidates:
        url = row["url"]
        if url not in seen or row["score"] > seen[url]["score"]:
            seen[url] = row
    top = sorted(seen.values(), key=lambda r: r["score"], reverse=True)[:10]

    if not top:
        print("No qualifying posts to digest this week.")
        return

    today = datetime.now(timezone.utc).strftime("%B %d, %Y")
    body_lines = [
        f"# Weekly Pain Point Digest — {today}",
        "",
        "The highest-signal unmet needs from founder and small-business "
        "subreddits this week. Each links to the original post — go upvote "
        "and comment on the source threads, not here.",
        "",
        "---",
        "",
    ]
    for i, row in enumerate(top, start=1):
        body_lines.append(f"**{i}. [{row['title']}]({row['url']})**")
        body_lines.append(
            f"r/{row['subreddit']} · {row['score']} upvotes · "
            f"{row['num_comments']} comments"
        )
        if row["snippet"]:
            body_lines.append(f"> {row['snippet'].strip()}...")
        body_lines.append("")

    body_lines.extend([
        "---",
        "",
        "*This digest is curated weekly. Found a recurring pattern across "
        "multiple posts? That's the signal you want. Reply with which one "
        "you'd actually build.*",
    ])

    title = f"Weekly Pain Point Digest — {today}"
    body = "\n".join(body_lines)

    submission = REDDIT.subreddit(TARGET_SUBREDDIT).submit(
        title=title, selftext=body
    )
    print(f"Posted digest: {submission.url}")


# -------------------- Entrypoint --------------------

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"scan", "digest"}:
        print("Usage: python painpoint_bot.py [scan|digest]")
        sys.exit(1)
    {"scan": scan, "digest": digest}[sys.argv[1]]()
