import json
import os
import urllib.parse
from datetime import datetime, timedelta, timezone

from patreon_tools import clean, discord, patreon, same, to_text

START = "2027-01-01T05:40:00+00:00"
MAX_AGE_DAYS = 7
MAX_TEXT = 3500
BETA_WORD = "beta"
PUBLIC = ("information", "new-announcements", "members")
BETA = ("beta test", "announcements", "beta tester")
TEST_CHANNEL = "private-channel"
LIVE = os.environ.get("LIVE") == "true"
TEST_LINK = os.environ.get("TEST_LINK", "").strip()


def place(guild, where):
    channels = discord(f"/guilds/{guild}/channels")
    groups = {c["id"]: clean(c["name"]) for c in channels if c["type"] == 4}
    channel = next(c["id"] for c in channels if clean(c["name"]) == where[1] and groups.get(c.get("parent_id")) == where[0])
    return channel, next(r["id"] for r in discord(f"/guilds/{guild}/roles") if clean(r["name"]) == where[2])


def moment(post):
    return datetime.fromisoformat(post["published_at"].replace("Z", "+00:00"))


def route(post, tiers, beta):
    allowed = {str(t) for t in post["tiers"] or []}
    if post["is_public"] or allowed >= tiers:
        return "public"
    return "beta" if allowed and allowed <= beta else None


def link_of(post):
    return urllib.parse.urljoin("https://www.patreon.com", post["url"])


def message(post, spot, role, ping):
    text = to_text(post["content"])[:MAX_TEXT] if post["is_public"] or spot == "beta" else ""
    embed = {"title": (post["title"] or "New post")[:256], "url": link_of(post), "description": text, "color": 16345172}
    return {"content": f"<@&{role}>", "embeds": [embed], "allowed_mentions": {"roles": [role] if ping else [], "parse": []}}


def run_live(posts, spots, tiers, beta, now):
    recent = {k: discord(f"/channels/{c}/messages?limit=100") for k, (c, _) in spots.items()}
    oldest = max(datetime.fromisoformat(START), now - timedelta(days=MAX_AGE_DAYS))
    for p in posts:
        if moment(p) < oldest:
            continue
        spot = route(p, tiers, beta)
        if not spot:
            print("skipped, mixed tiers")
            continue
        full = f"{p['title']}\n{to_text(p['content'])}"
        if any(link_of(p) in json.dumps(m["embeds"]) or same(m["content"], full) for m in recent[spot]):
            continue
        channel, role = spots[spot]
        discord(f"/channels/{channel}/messages", message(p, spot, role, True))
        print("posted to", spot)


def run_test(guild, posts, spots, tiers, beta):
    target = next(c["id"] for c in discord(f"/guilds/{guild}/channels") if clean(c["name"]) == TEST_CHANNEL)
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
    posts, q = [], {"fields[post]": "title,content,url,published_at,is_public,tiers"}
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
