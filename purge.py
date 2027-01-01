import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TIMEZONE = "America/Los_Angeles"
MAX_MESSAGES = 1000
API = "https://discord.com/api/v10"
TOKEN = os.environ.get("DISCORD_TOKEN", "")
TARGET = os.environ.get("TARGET_USER", "").strip().lstrip("@").lower()
DAY = os.environ.get("TARGET_DAY", "").strip()
DELETE = os.environ.get("REALLY_DELETE", "") == "true"


def call(method, path, body=None):
    while True:
        headers = {"Authorization": "Bot " + TOKEN, "User-Agent": "TheWatcher (private, 1.0)", "Content-Type": "application/json"}
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(float(json.loads(e.read().decode()).get("retry_after", 2)) + 0.5)


def find_user(guild):
    if re.fullmatch(r"\d{17,20}", TARGET):
        return TARGET
    found = call("GET", f"/guilds/{guild}/members/search?limit=100&query=" + urllib.parse.quote(TARGET))
    exact = [m["user"]["id"] for m in found if m["user"]["username"].lower() == TARGET]
    if len(exact) != 1:
        sys.exit("no exact username match, use their username (not display name) or their user ID")
    return exact[0]


def snowflake(moment):
    return (int(moment.timestamp() * 1000) - 1420070400000) << 22


def collect(channel, user, start, end):
    found, after = [], start - 1
    while True:
        page = call("GET", f"/channels/{channel}/messages?limit=100&after={after}")
        found += [m["id"] for m in page if m["author"]["id"] == user and int(m["id"]) < end]
        if len(page) < 100:
            return found
        after = max(int(m["id"]) for m in page)
        if after >= end:
            return found


def remove(channel, ids):
    for i in range(0, len(ids), 100):
        part = ids[i:i + 100]
        if len(part) == 1:
            call("DELETE", f"/channels/{channel}/messages/{part[0]}")
        else:
            call("POST", f"/channels/{channel}/messages/bulk-delete", {"messages": part})


def main():
    if not TOKEN or not TARGET:
        sys.exit("missing DISCORD_TOKEN or username")
    zone = ZoneInfo(TIMEZONE)
    now = datetime.now(zone)
    day = datetime.strptime(DAY, "%Y-%m-%d") if DAY else now.replace(tzinfo=None)
    first = datetime(day.year, day.month, day.day, tzinfo=zone)
    if first > now or now - first > timedelta(days=13):
        sys.exit("day has to be within the last 13 days")
    following = first.replace(tzinfo=None) + timedelta(days=1)
    start, end = snowflake(first), snowflake(following.replace(tzinfo=zone))

    guild = json.load(open("config.json"))["guild_id"]
    user = find_user(guild)
    places = [c for c in call("GET", f"/guilds/{guild}/channels") if c["type"] in (0, 2, 5, 13)]
    places += call("GET", f"/guilds/{guild}/threads/active")["threads"]

    hits, hidden = {}, []
    for c in places:
        if not c.get("last_message_id") or int(c["last_message_id"]) < start:
            continue
        try:
            ids = collect(c["id"], user, start, end)
        except urllib.error.HTTPError as e:
            if e.code != 403:
                raise
            hidden.append(c["name"])
            continue
        if ids:
            hits[c["id"]] = (c["name"], ids)

    total = sum(len(ids) for _, ids in hits.values())
    for name, ids in hits.values():
        print(f"#{name}: {len(ids)}")
    print(f"{total} messages found on {first:%Y-%m-%d}, {len(hidden)} channels the bot cannot read")
    if not DELETE:
        print("preview only, nothing deleted")
        return
    if total > MAX_MESSAGES:
        sys.exit(f"over the {MAX_MESSAGES} limit, nothing deleted")
    for channel, (name, ids) in hits.items():
        try:
            remove(channel, ids)
        except urllib.error.HTTPError as e:
            sys.exit(f"stopped at #{name}, error {e.code}: the bot needs Manage Messages")
    print(f"deleted {total}")


main()
