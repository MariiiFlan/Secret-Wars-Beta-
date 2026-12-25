# builds list.json from discord. runs on github every 15 min, nothing to host
# who gets in: anybody w the beta role who posted their mc name in the names channel, plus the always list
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://discord.com/api/v10"
TOKEN = os.environ.get("DISCORD_TOKEN", "")
NAME = re.compile(r"^[A-Za-z0-9_]{3,16}$")


def get(path):
    while True:
        req = urllib.request.Request(API + path, headers={"Authorization": "Bot " + TOKEN, "User-Agent": "BetaList (private, 1.0)"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(float(json.loads(e.read().decode()).get("retry_after", 2)) + 0.5)
                continue
            raise


def members(guild):
    out, after = [], "0"
    while True:
        page = get(f"/guilds/{guild}/members?limit=1000&after={after}")
        out += page
        if len(page) < 1000:
            return out
        after = page[-1]["user"]["id"]


def messages(channel):
    out, before = [], None
    while True:
        page = get(f"/channels/{channel}/messages?limit=100" + (f"&before={before}" if before else ""))
        out += page
        if len(page) < 100:
            return out
        before = page[-1]["id"]


def main():
    if not TOKEN:
        sys.exit("no DISCORD_TOKEN secret set")
    cfg = json.load(open("config.json"))
    seed = [n.lower() for n in json.load(open("seed.json"))["names"]]
    roles = set(cfg["beta_role_ids"])
    has_role = {m["user"]["id"] for m in members(cfg["guild_id"]) if roles & set(m.get("roles", []))}

    # newest message per person wins, so reposting a new name swaps it
    posted = {}
    ever = set()
    skipped = []
    for m in messages(cfg["names_channel_id"]):
        who = m["author"]["id"]
        if m["author"].get("bot"):
            continue
        text = m.get("content", "").strip()
        if not NAME.match(text):
            skipped.append(text[:40])
            continue
        ever.add(text.lower())
        if who not in posted:
            posted[who] = text.lower()

    linked = ever
    allowed = {n.lower() for n in cfg["always"] if not n.startswith("PUT_")}
    allowed |= {name for who, name in posted.items() if who in has_role}
    # old testers nobody can match to a discord account stay in till they post their name
    unlinked = [n for n in seed if n not in linked]
    allowed |= set(unlinked)

    removed = sorted(name for who, name in posted.items() if who not in has_role)
    hashes = sorted(hashlib.sha256((cfg["salt"] + ":" + n).encode()).hexdigest() for n in allowed)
    new = json.dumps({"hashes": hashes}, indent=0)
    old = open("list.json").read() if os.path.exists("list.json") else ""
    if new != old:
        open("list.json", "w").write(new)

    print(f"{len(allowed)} allowed, {len(has_role)} people have the role, {len(posted)} posted a name")
    print(f"no role so not on the list ({len(removed)}): " + ", ".join(removed))
    print(f"old testers not matched to discord, still allowed ({len(unlinked)}): " + ", ".join(unlinked))
    print(f"messages that arent just a name ({len(skipped)}): " + " | ".join(skipped[:30]))


main()
