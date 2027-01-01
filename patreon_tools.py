import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from html import unescape

AGENT = "TheWatcher (private, 1.0)"


def call(url, auth, body=None):
    while True:
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers={"Authorization": auth, "User-Agent": AGENT, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 429:
                sys.exit(f"{urllib.parse.urlparse(url).netloc} said {e.code}, check the token and permissions")
            time.sleep(5)


def patreon(path, **q):
    return call("https://www.patreon.com/api/oauth2/v2" + path + "?" + urllib.parse.urlencode(q), "Bearer " + os.environ["PATREON_TOKEN"])


def discord(path, body=None):
    return call("https://discord.com/api/v10" + path, "Bot " + os.environ["DISCORD_TOKEN"], body)


def clean(name):
    return re.sub(r"[^a-z0-9\- ]", "", name.lower()).strip()


def to_text(html):
    t = re.sub(r'<a [^>]*href="(http[^"]+)"[^>]*>(.*?)</a>', r"[\2](\1)", html or "", flags=re.S)
    t = re.sub(r"<li[^>]*>", "\n- ", t)
    t = re.sub(r"<br[^>]*>|</(p|div|h\d|ul|ol)>", "\n", t)
    return re.sub(r"\n{3,}", "\n\n", unescape(re.sub(r"<[^>]+>", "", t))).strip()


def plain(t):
    return re.sub(r"[\W_]+", " ", re.sub(r"<[@#][!&]?\d+>|\]\([^)]*\)", " ", t)).strip().lower()


def same(a, b):
    a, b = plain(a), plain(b)
    return bool(a and b) and SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.8
