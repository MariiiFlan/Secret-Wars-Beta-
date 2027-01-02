import json
import os
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from html import unescape

from patreon_tools import clean, discord, patreon, same, to_text

START = "2027-01-01T05:40:00+00:00"
MAX_AGE_DAYS = 7
MAX_TEXT = 1700
BOT_ID = "1585918165416681484"
BETA_WORD = "beta"
PUBLIC = ("1357748237452316714", "members")
BETA = ("1270966008286412882", "beta tester")
YOUTUBE = r"(?:youtu\.be/|youtube\.com/(?:shorts/|live/|embed/|watch\?(?:[^\s\"'<>]*&)?v=))([\w-]{11})"
TEST_CHANNEL = "1105996014197944420"
LIVE = os.environ.get("LIVE") == "true"
TEST_LINK = os.environ.get("TEST_LINK", "").strip()


def place(guild, where):
    return where[0], next(r["id"] for r in discord(f"/guilds/{guild}/roles") if clean(r["name"]) == where[1])


def when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def moment(post):
    return when(post["published_at"])


def route(post, tiers, beta):
    allowed = {str(t) for t in post["tiers"] or []}
    if post["is_public"] or allowed >= tiers:
        return "public"
    return "beta" if allowed and allowed <= beta else None


def link_of(post):
    return urllib.parse.urljoin("https://www.patreon.com", post["url"])


def video_of(post):
    found = re.search(YOUTUBE, unescape(f"{post.get('embed_url') or ''} {post['content'] or ''}"))
    return found and found[1]


def words_of(post, video=None):
    text = re.sub(r"\[(https?://[^\]]+)\]\(https?://[^)]+\)", r"\1", to_text(post["content"]))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(l for l in text.split("\n") if not video or video not in l)).strip()


def message(post, spot, role, ping):
    shown = post["is_public"] or spot == "beta"
    video = video_of(post) if shown else None
    text = words_of(post, video) if shown else ""
    short = len(text) > MAX_TEXT
    if short:
        text = text[:MAX_TEXT].rsplit(None, 1)[0] + "..."
    if video:
        parts = [f"<@&{role}>", text, f"https://youtu.be/{video}"]
        content = "\n".join(p for p in parts if p)
    else:
        link = link_of(post) if short or spot == "beta" or not text else ""
        content = "\n\n".join(p for p in (f"<@&{role}>", text or post["title"] or "New post", link) if p)
    return {"content": content, "allowed_mentions": {"roles": [role] if ping else [], "parse": []}}


def already_up(post, spot, role, sent):
    video = video_of(post)
    if video and any(video in m["content"] + json.dumps(m["embeds"]) for m in sent):
        return True
    mine = [when(m["timestamp"]) for m in sent if m["author"]["id"] == BOT_ID]
    if mine and moment(post) < max(mine) - timedelta(minutes=1):
        return True
    near = [m for m in sent if when(m["timestamp"]) > moment(post) - timedelta(days=1)]
    return not video and any(same(m["content"], message(post, spot, role, False)["content"]) for m in near)


def run_live(posts, spots, tiers, beta, now):
    recent = {}
    oldest = max(when(START), now - timedelta(days=MAX_AGE_DAYS))
    for p in posts:
        spot = route(p, tiers, beta)
        if moment(p) < oldest or not spot:
            continue
        channel, role = spots[spot]
        try:
            if spot not in recent:
                recent[spot] = discord(f"/channels/{channel}/messages?limit=100")
            if already_up(p, spot, role, recent[spot]):
                continue
            discord(f"/channels/{channel}/messages", message(p, spot, role, True))
            print("posted to", spot)
        except SystemExit as e:
            print("could not post to", spot, "-", e)


def run_test(guild, posts, spots, tiers, beta):
    target = TEST_CHANNEL
    usable = [p for p in posts if route(p, tiers, beta)]
    quiet = {"allowed_mentions": {"parse": []}}
    if usable:
        spot = route(usable[-1], tiers, beta)
        channel, role = spots[spot]
        discord(f"/channels/{target}/messages", {"content": f"**Test, nobody got pinged.** This would go to <#{channel}>:", **quiet})
        discord(f"/channels/{target}/messages", message(usable[-1], spot, role, False))
    if TEST_LINK:
        discord(f"/channels/{target}/messages", {"content": TEST_LINK, **quiet})
    print("test sent," if usable or TEST_LINK else "nothing to send,", len(usable), "posts can be copied")


def main():
    guild = json.load(open("config.json"))["guild_id"]
    data = patreon("/campaigns", **{"include": "tiers", "fields[tier]": "title,amount_cents,published"})
    live = {t["id"]: t["attributes"] for t in data["included"] if t["type"] == "tier" and t["attributes"]["published"]}
    floor = min((t["amount_cents"] for t in live.values() if BETA_WORD in (t["title"] or "").lower()), default=None)
    beta = {i for i, t in live.items() if floor is not None and t["amount_cents"] >= floor}
    print("beta and up:", ", ".join(live[i]["title"] for i in beta) or "none found")
    spots = {"public": place(guild, PUBLIC), "beta": place(guild, BETA)}
    posts, q = [], {"fields[post]": "title,content,url,embed_url,published_at,is_public,tiers"}
    while True:
        page = patreon(f"/campaigns/{data['data'][0]['id']}/posts", **q)
        posts += [p["attributes"] for p in page["data"] if p["attributes"]["published_at"]]
        cursor = ((page["meta"]["pagination"].get("cursors")) or {}).get("next")
        if not cursor:
            break
        q["page[cursor]"] = cursor
    now = datetime.now(timezone.utc)
    posts = sorted((p for p in posts if moment(p) <= now), key=moment)
    print(len(posts), "posts on Patreon")
    if LIVE:
        run_live(posts, spots, set(live), beta, now)
    else:
        run_test(guild, posts, spots, set(live), beta)
    print("done")


main()
