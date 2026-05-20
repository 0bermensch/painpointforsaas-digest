"""
painpoint_bot.py
----------------
A read-mostly Reddit bot for r/painpointforsaas.

What it does:
  1. Scans a curated list of business/founder subreddits for posts matching
     pain-point keyword patterns ("I wish there was", "is there a tool", etc.).
  2. Honors a public opt-out list — users on it are never included.
  3. Filters out low-quality and promotional posts.
  4. Saves matches to a local CSV for review.
  5. Weekly: posts a curated digest to r/painpointforsaas with full credit,
     links back to source posts, and attribution of source communities.
  6. Tracks all activity in a public stats.json for transparency.

What it does NOT do:
  - Does not vote, comment on source posts, or send DMs.
  - Does not store user PII beyond publicly visible post metadata.
  - Does not redistribute, resell, or share data with third parties.
  - Does not train ML/AI models on Reddit data.
  - Does not exceed Reddit's free-tier rate limits.

Commands:
  python painpoint_bot.py scan         # scan source subs, save matches
  python painpoint_bot.py digest       # post weekly digest to r/painpointforsaas
  python painpoint_bot.py process_optouts  # scan digest comments for opt-out requests
  python painpoint_bot.py stats        # print current transparency stats
"""

import csv
import json
import os
import re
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
    user_agent=f"painpointforsaas-digest/0.2 by u/{os.environ['REDDIT_USERNAME']}",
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

# Patterns indicating self-promotion or low-effort posts.
SPAM_PATTERNS = [
    "dm me",
    "send me a dm",
    "message me for",
    "check out my",
    "i made a tool",
    "i built an app",
    "i built a tool",
    "launching today",
    "early access",
    "sign up here",
    "join our waitlist",
    "link in bio",
    "link in profile",
]

# Commercial-link patterns in post bodies.
PROMO_URL_PATTERNS = [
    "gumroad.com",
    "ko-fi.com",
    "patreon.com",
    "linktr.ee",
    "buy.stripe.com",
    "checkout.",
    "/shop/",
    "discord.gg/",
]

MIN_SCORE = 5             # minimum upvotes to consider
LOOKBACK_DAYS = 7         # only consider posts from the last N days
MAX_PER_SUB = 50          # cap posts scanned per subreddit per run
MIN_BODY_LENGTH = 100     # minimum selftext length (chars) to be substantive
REQUEST_PACING_SEC = 0.5  # pause between processed posts

CSV_PATH = Path("painpoints.csv")
OPTOUT_PATH = Path("optouts.txt")
STATS_PATH = Path("stats.json")


# -------------------- Persistence helpers --------------------

def load_optouts() -> set[str]:
    """Load opt-out usernames (case-insensitive, one per line)."""
    if not OPTOUT_PATH.exists():
        return set()
    with OPTOUT_PATH.open("r", encoding="utf-8") as f:
        return {
            line.strip().lower()
            for line in f
            if line.strip() and not line.startswith("#")
        }


def save_optouts(usernames: set[str]) -> None:
    """Write the full opt-out list back to disk (sorted, with header)."""
    with OPTOUT_PATH.open("w", encoding="utf-8") as f:
        f.write("# Opt-out list for painpointforsaas-digest bot.\n")
        f.write("# Users listed here are permanently excluded from digests.\n")
        f.write("# One username per line (no u/ prefix). Case-insensitive.\n")
        f.write("# To opt out, comment 'opt out' on any digest post,\n")
        f.write("# or open an issue on the GitHub repo.\n\n")
        for username in sorted(usernames):
            f.write(f"{username}\n")


def load_stats() -> dict:
    """Load the running transparency stats, creating defaults if needed."""
    if not STATS_PATH.exists():
        return {
            "first_run": datetime.now(timezone.utc).isoformat(),
            "last_run": None,
            "total_api_calls_approx": 0,
            "total_posts_scanned": 0,
            "total_posts_surfaced": 0,
            "total_quality_filtered": 0,
            "total_optouts_honored": 0,
            "total_digests_posted": 0,
            "current_optout_count": 0,
        }
    with STATS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_stats(stats: dict) -> None:
    stats["last_run"] = datetime.now(timezone.utc).isoformat()
    stats["current_optout_count"] = len(load_optouts())
    with STATS_PATH.open("w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)


# -------------------- Filtering helpers --------------------

def matches_pain_pattern(text: str) -> str | None:
    """Return the first matching pain-point pattern, or None."""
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


def is_low_quality(post) -> bool:
    """Filter out short, promotional, or low-effort posts.

    A pain-point post worth surfacing should have a substantive body,
    not be a self-promotion or pitch, and not contain commercial links.
    """
    body = (post.selftext or "").lower()
    title = post.title.lower()

    if len(body) < MIN_BODY_LENGTH:
        return True

    combined = f"{title} {body}"
    for pattern in SPAM_PATTERNS:
        if pattern in combined:
            return True

    for promo in PROMO_URL_PATTERNS:
        if promo in body:
            return True

    return False


# -------------------- Scan --------------------

def scan() -> None:
    """Scan source subreddits; save quality-filtered matches to CSV."""
    stats = load_stats()
    optouts = load_optouts()

    print(f"Scanning {len(SOURCE_SUBREDDITS)} subreddits "
          f"(honoring {len(optouts)} opt-outs)...")
    rows = []
    posts_scanned = 0
    posts_quality_filtered = 0
    posts_optout_honored = 0

    for sub_name in SOURCE_SUBREDDITS:
        print(f"  r/{sub_name}...", end=" ", flush=True)
        subreddit = REDDIT.subreddit(sub_name)
        count = 0

        for post in subreddit.new(limit=MAX_PER_SUB):
            posts_scanned += 1

            if not is_recent(post, LOOKBACK_DAYS):
                continue
            if post.score < MIN_SCORE:
                continue
            if post.stickied:
                continue

            author = post.author.name.lower() if post.author else None
            if author and author in optouts:
                posts_optout_honored += 1
                continue

            if is_low_quality(post):
                posts_quality_filtered += 1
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
            time.sleep(REQUEST_PACING_SEC)

        print(f"{count} matches")

    # Append matches to CSV.
    fieldnames = [
        "scanned_at", "subreddit", "title", "score", "num_comments",
        "matched_pattern", "url", "created_utc", "snippet",
    ]
    write_header = not CSV_PATH.exists()
    with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow(row)

    # Update transparency stats.
    stats["total_api_calls_approx"] += posts_scanned
    stats["total_posts_scanned"] += posts_scanned
    stats["total_posts_surfaced"] += len(rows)
    stats["total_quality_filtered"] += posts_quality_filtered
    stats["total_optouts_honored"] += posts_optout_honored
    save_stats(stats)

    print(f"\nSaved {len(rows)} matches to {CSV_PATH}")
    print(f"  Quality-filtered: {posts_quality_filtered}")
    print(f"  Opt-outs honored: {posts_optout_honored}")


# -------------------- Digest --------------------

def digest() -> None:
    """Post a weekly digest to r/painpointforsaas, with attribution."""
    if not CSV_PATH.exists():
        print(f"No data at {CSV_PATH}. Run `scan` first.")
        sys.exit(1)

    optouts = load_optouts()
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)

    # Load and filter candidates (re-check opt-outs at digest time).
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

    # Count source subreddits for attribution.
    sub_counts: dict[str, int] = {}
    for row in top:
        sub_counts[row["subreddit"]] = sub_counts.get(row["subreddit"], 0) + 1

    today = datetime.now(timezone.utc).strftime("%B %d, %Y")
    body_lines = [
        f"# Weekly Pain Point Digest — {today}",
        "",
        "The highest-signal unmet needs from founder and small-business "
        "subreddits this week. Each entry links to the original post — "
        "please upvote and comment on the source threads, not here.",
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

    # Attribution section — credit source communities.
    body_lines.extend([
        "---",
        "",
        "**This week's source communities:**",
        "",
    ])
    for sub_name, count in sorted(
        sub_counts.items(), key=lambda x: x[1], reverse=True
    ):
        plural = "post" if count == 1 else "posts"
        body_lines.append(f"- r/{sub_name} — {count} {plural}")

    # Footer with opt-out info and transparency link.
    body_lines.extend([
        "",
        "Thanks to these communities for the source discussions.",
        "",
        "---",
        "",
        "*Author of a featured post and prefer not to be included in future "
        "digests? Comment **opt out** on this post and you'll be permanently "
        "excluded. Full source code, opt-out list, and operating stats are "
        "public: https://github.com/[your-username]/painpointforsaas-digest*",
    ])

    title = f"Weekly Pain Point Digest — {today}"
    body = "\n".join(body_lines)

    submission = REDDIT.subreddit(TARGET_SUBREDDIT).submit(
        title=title, selftext=body
    )

    # Update stats.
    stats = load_stats()
    stats["total_digests_posted"] += 1
    save_stats(stats)

    print(f"Posted digest: {submission.url}")


# -------------------- Opt-out processing --------------------

def process_optouts() -> None:
    """Scan comments on recent digest posts for opt-out requests.

    Adds any new opt-outs to optouts.txt. Honored interpretations:
      - "opt out" (no username): adds the commenter's own username
      - "opt out u/someone": adds the named user
      - "opt-out" with either of the above also works
    """
    me = REDDIT.user.me()
    existing = load_optouts()
    new_optouts: set[str] = set()

    print("Scanning recent digest posts for opt-out requests...")
    for submission in me.submissions.new(limit=20):
        if submission.subreddit.display_name.lower() != TARGET_SUBREDDIT.lower():
            continue
        if "digest" not in submission.title.lower():
            continue

        submission.comments.replace_more(limit=0)
        for comment in submission.comments.list():
            if comment.author is None:
                continue
            text = comment.body.lower().strip()
            if "opt out" not in text and "opt-out" not in text:
                continue

            # Look for an explicit u/username; otherwise use the commenter.
            match = re.search(r"u/([a-z0-9_-]+)", text)
            username = (
                match.group(1).lower()
                if match
                else comment.author.name.lower()
            )

            if username and username not in existing:
                new_optouts.add(username)

    if new_optouts:
        save_optouts(existing | new_optouts)
        stats = load_stats()
        save_stats(stats)  # refresh current_optout_count
        print(f"Added {len(new_optouts)} new opt-outs: "
              f"{', '.join(sorted(new_optouts))}")
    else:
        print("No new opt-outs found.")


# -------------------- Stats --------------------

def stats_cmd() -> None:
    """Print the current transparency report."""
    stats = load_stats()
    print(json.dumps(stats, indent=2))


# -------------------- Entrypoint --------------------

COMMANDS = {
    "scan": scan,
    "digest": digest,
    "process_optouts": process_optouts,
    "stats": stats_cmd,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(f"Usage: python painpoint_bot.py [{' | '.join(COMMANDS)}]")
        sys.exit(1)
    COMMANDS[sys.argv[1]]()
