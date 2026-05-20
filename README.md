# painpointforsaas-digest

A small, read-mostly Reddit bot that curates pain-point posts from public
founder/small-business subreddits and posts a weekly digest to
[r/painpointforsaas](https://reddit.com/r/painpointforsaas), with full credit
and links back to the original posts.

## What it does

1. **Scan** — Reads recent posts from a curated list of source subreddits
   (r/SaaS, r/Entrepreneur, r/smallbusiness, r/startups, r/SideProject,
   r/indiehackers) and filters for posts matching pain-point keyword patterns
   ("I wish there was", "is there a tool that", "why doesn't anyone", etc.).
2. **Save** — Matches are saved locally to a CSV file for human review.
3. **Digest** — Once per week, the top 10 highest-engagement matches are
   assembled into a curated digest post on r/painpointforsaas. Each entry
   links to the original post — readers are directed back to the source.

## What it does NOT do

- No voting, no commenting, no DMs.
- No PII storage beyond what is publicly attached to posts (username, title,
  link).
- No redistribution, resale, or third-party sharing of Reddit data.
- No use of Reddit data to train ML or AI models.
- Read traffic is well below Reddit's free-tier rate limits (under 1,000
  calls per week, with 0.5s pacing between requests).

## Why this benefits Redditors

- Posters in source subreddits get additional visibility for their problems,
  with traffic driven back to the original threads.
- Founders and builders on r/painpointforsaas get a curated weekly map of
  real, validated unmet needs to build against.
- Original authors retain full credit and ownership — the digest only
  surfaces and links, it does not republish content.

## Setup

```bash
pip install praw python-dotenv
cp .env.example .env
# Fill in credentials in .env
python painpoint_bot.py scan      # scan for pain-point posts
python painpoint_bot.py digest    # post weekly digest
```

## Compliance

- Operates under Reddit's Data API Terms and Responsible Builder Policy.
- Read-only access to public subreddits; posting limited to one subreddit
  the operator moderates (r/painpointforsaas).
- All source posts are credited and linked; no content is republished.
