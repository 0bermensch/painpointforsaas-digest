# painpointforsaas-digest

A small, read-mostly Reddit bot that curates pain-point posts from public
founder/small-business subreddits and posts a weekly digest to
[r/painpointforsaas](https://reddit.com/r/painpointforsaas), with full credit
and links back to the original posts.

## What it does

1. **Scan** — Reads recent posts from a fixed list of source subreddits
   (r/SaaS, r/Entrepreneur, r/smallbusiness, r/startups, r/SideProject,
   r/indiehackers) and filters for posts matching pain-point keyword
   patterns ("I wish there was", "is there a tool that", etc.).
2. **Filter** — Excludes opt-outs and screens out low-effort, promotional,
   or commercial posts.
3. **Save** — Matches are saved to a local CSV for review.
4. **Digest** — Once per week, the top 10 highest-engagement matches are
   assembled into a curated post on r/painpointforsaas. Each entry links
   to the original post — readers are directed back to source threads.
5. **Honor opt-outs** — A separate command scans comments on recent
   digests for opt-out requests and permanently excludes those users.

## What it does NOT do

- No voting, no commenting on source posts, no DMs.
- No PII storage beyond publicly visible post metadata (username, title, link).
- No redistribution, resale, or third-party sharing of Reddit data.
- No use of Reddit data to train ML or AI models.
- Read traffic well below Reddit's free-tier rate limits (typically under
  1,000 calls per week; 0.5s pacing between processed posts).

## How this benefits Redditors

The bot is designed to be additive to Reddit, not extractive:

- **Source post authors** receive additional visibility — every digest entry
  is a clickable link driving traffic, upvotes, and comments back to the
  original thread. Content is never republished.
- **Authors can opt out at any time** by commenting "opt out" on any digest.
  Opt-outs are permanent and listed publicly in `optouts.txt`.
- **Source communities are publicly credited** in every digest with a
  per-subreddit attribution section.
- **Quality filtering** keeps promotional and low-effort posts out of
  digests, so source communities aren't amplified for spam.
- **r/painpointforsaas members** get a regular, curated map of validated
  unmet needs across the founder ecosystem.
- **All bot activity is logged publicly** in `stats.json` — anyone can
  verify what the bot is actually doing.

## Files in this repo

- `painpoint_bot.py` — the complete bot script (the only code that
  accesses the Reddit API).
- `optouts.txt` — public opt-out list. Anyone listed here is excluded.
- `stats.json` — public transparency report. Updated on every run.
- `.env.example` — required credentials (real `.env` is gitignored).

## Setup

```bash
pip install praw python-dotenv
cp .env.example .env
# Fill in credentials in .env
python painpoint_bot.py scan             # scan source subs for pain points
python painpoint_bot.py digest           # post weekly digest
python painpoint_bot.py process_optouts  # honor new opt-out requests
python painpoint_bot.py stats            # print transparency report
```

## Compliance

- Operates under Reddit's Data API Terms and Responsible Builder Policy.
- Read access to public subreddits only; posting limited to r/painpointforsaas
  (operated by the bot owner as moderator).
- All source posts are credited and linked. No content is republished.
- Opt-out list is honored on every scan and re-checked at digest time.
- Bot activity is publicly logged for independent verification.
