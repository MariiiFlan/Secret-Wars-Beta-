import json
import os
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from html import unescape

from patreon_tools import clean, discord, patreon, same, to_text

START = "2027-01-01T05:40:00+00:00"
MAX_AGE_DAYS = 7
MAX_TEXT = 3500
BETA_WORD = "beta"
PUBLIC = ("1357748237452316714", "members")
BETA = ("1270966008286412882", "beta tester")
YOUTUBE = r"(?:youtu\.be/|youtube\.com/(?:shorts/|live/|embed/|watch\?(?:[^\s\"'<>]*&)?v=))([\w-]{11})"
TEST_CHANNEL = "1105996014197944420"
LIVE = os.environ.get("LIVE") == "true"
TEST_LINK = os.environ.get("TEST_LINK", "").strip()


def place(guild, where):
    return where[0], next(r["id"] for r in discord(f"/guilds/{guild}/roles") if clean(r["name"]) == where[1])


def moment(post):
    return datetime.fromisoformat(post["published_at"].replace("Z", "+00:00"))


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


def video_text(post, video):
    lines = to_text(post["content"]).split("\n")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(l for l in lines if video not in l)).strip()[:1800]


def message(post, spot, role, ping):
    video = video_of(post)
    if video and (post["is_public"] or spot == "beta"):
        parts = [f"<@&{role}>", video_text(post, video), f"https://youtu.be/{video}"]
        return {"content": "\n".join(p for p in parts if p), "allowed_mentions": {"roles": [role] if ping else [], "parse": []}}
    text = to_text(post["content"])[:MAX_TEXT] if post["is_public"] or spot == "beta" else ""
    embed = {"title": (post["title"] or "New post")[:256], "url": link_of(post), "description": text, "color": 16345172}
    return {"content": f"<@&{role}>", "embeds": [embed], "allowed_mentions": {"roles": [role] if ping else [], "parse": []}}


def run_live(posts, spots, tiers, beta, now):
    recent = {}
    oldest = max(datetime.fromisoformat(START), now - timedelta(days=MAX_AGE_DAYS))
    for p in posts:
        if moment(p) < oldest:
            continue
        spot = route(p, tiers, beta)
        if not spot:
            print("skipped, mixed tiers")
            continue
        channel, role = spots[spot]
        if spot not in recent:
            recent[spot] = discord(f"/channels/{channel}/messages?limit=100")
        full = f"{p['title']}\n{to_text(p['content'])}"
        video = video_of(p)
        if video and any(video in m["content"] + json.dumps(m["embeds"]) for m in recent[spot]):
            print("skipped, that video is already there")
            continue
        if any(link_of(p) in json.dumps(m["embeds"]) or same(m["content"], full) for m in recent[spot]):
            continue
        discord(f"/channels/{channel}/messages", message(p, spot, role, True))
        print("posted to", spot)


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
