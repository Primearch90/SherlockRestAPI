import csv
import glob
import io
import json
import os
import re
import subprocess
import tempfile
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import cv2
import numpy as np
import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, request
from insightface.app import FaceAnalysis
from PIL import Image

app = Flask(__name__)

# Initialize InsightFace with high-precision antelopev2 model (pre-cached in /root/.insightface/models/antelopev2/)
INSIGHTFACE_ROOT = os.environ.get(
    "INSIGHTFACE_ROOT",
    "/root/.insightface" if os.path.isdir("/root/.insightface/models/antelopev2") else os.path.expanduser("~/.insightface"),
)
print(f"Loading InsightFace antelopev2 model from {INSIGHTFACE_ROOT}...")
face_app = FaceAnalysis(name="antelopev2", root=INSIGHTFACE_ROOT, providers=["CPUExecutionProvider"])
face_app.prepare(ctx_id=-1, det_size=(640, 640))
print("InsightFace antelopev2 model loaded successfully.")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
USERNAME_REGEX = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9._+-]{1,28}[a-zA-Z0-9])?$")

SOCIAL_DOMAINS = {
    # Major Social & Microblogging
    "instagram.com": "Instagram",
    "facebook.com": "Facebook",
    "fb.com": "Facebook",
    "x.com": "X",
    "twitter.com": "Twitter",
    "threads.net": "Threads",
    "bsky.app": "Bluesky",
    "mastodon.social": "Mastodon",
    "mastodon.online": "Mastodon",
    "mastodon.world": "Mastodon",
    "fosstodon.org": "Mastodon",
    "hachyderm.io": "Mastodon",
    "infosec.exchange": "Mastodon",
    "truthsocial.com": "Truth Social",
    "gab.com": "Gab",
    "parler.com": "Parler",
    "gettr.com": "GETTR",
    "minds.com": "Minds",
    "mewe.com": "MeWe",
    "vk.com": "VK",
    "ok.ru": "Odnoklassniki",
    "weibo.com": "Weibo",
    "xiaohongshu.com": "Xiaohongshu",
    "douban.com": "Douban",
    "line.me": "LINE",
    "kakao.com": "Kakao",
    "band.us": "BAND",
    "snapchat.com": "Snapchat",
    "t.me": "Telegram",
    "telegram.me": "Telegram",
    "whatsapp.com": "WhatsApp",
    "signal.me": "Signal",
    "discord.com": "Discord",
    "discord.gg": "Discord",
    "clubhouse.com": "Clubhouse",
    "lemon8-app.com": "Lemon8",
    "bereal.com": "BeReal",
    "nextdoor.com": "Nextdoor",
    "ello.co": "Ello",
    "counter.social": "CounterSocial",
    "cohost.org": "Cohost",
    "hive.blog": "Hive",
    "steemit.com": "Steemit",
    "peakd.com": "PeakD",
    "warpcast.com": "Warpcast",
    "farcaster.xyz": "Farcaster",
    "hey.xyz": "Lens",
    "micro.blog": "Micro.blog",
    "tumblr.com": "Tumblr",
    "livejournal.com": "LiveJournal",
    "dreamwidth.org": "Dreamwidth",
    "wordpress.com": "WordPress",
    "blogger.com": "Blogger",
    "blogspot.com": "Blogspot",
    "medium.com": "Medium",
    "substack.com": "Substack",
    "ghost.io": "Ghost",
    "quora.com": "Quora",
    "ask.fm": "ASKfm",
    "tellonym.me": "Tellonym",
    # Visual, Photography, Art & Pinterest
    "pinterest.com": "Pinterest",
    "pinterest.co.uk": "Pinterest",
    "pinterest.de": "Pinterest",
    "pinterest.fr": "Pinterest",
    "pinterest.ca": "Pinterest",
    "pinterest.jp": "Pinterest",
    "pinterest.es": "Pinterest",
    "pinterest.it": "Pinterest",
    "pinterest.com.au": "Pinterest",
    "pin.it": "Pinterest",
    "flickr.com": "Flickr",
    "500px.com": "500px",
    "unsplash.com": "Unsplash",
    "pexels.com": "Pexels",
    "vsco.co": "VSCO",
    "behance.net": "Behance",
    "dribbble.com": "Dribbble",
    "deviantart.com": "DeviantArt",
    "artstation.com": "ArtStation",
    "pixiv.net": "Pixiv",
    "furaffinity.net": "Fur Affinity",
    "newgrounds.com": "Newgrounds",
    "weheartit.com": "We Heart It",
    "eyeem.com": "EyeEm",
    "smugmug.com": "SmugMug",
    "youpic.com": "YouPic",
    "glass.photo": "Glass",
    "cara.app": "Cara",
    "inkblot.art": "Inkblot",
    "toyhou.se": "Toyhouse",
    "sketchfab.com": "Sketchfab",
    "cgtrader.com": "CGTrader",
    "turbosquid.com": "TurboSquid",
    "polycount.com": "Polycount",
    "figma.com": "Figma",
    "canva.com": "Canva",
    "carbonmade.com": "Carbonmade",
    "coroflot.com": "Coroflot",
    "format.com": "Format",
    "cargocollective.com": "Cargo",
    "read.cv": "Read.cv",
    "bento.me": "Bento",
    "about.me": "about.me",
    "linktr.ee": "Linktree",
    "bio.link": "Bio.link",
    "beacons.ai": "Beacons",
    "carrd.co": "Carrd",
    "taplink.cc": "Taplink",
    "lnk.bio": "Lnk.Bio",
    "milkshake.app": "Milkshake",
    "stan.store": "Stan",
    "campsite.bio": "Campsite",
    "solo.to": "solo.to",
    # Video, Streaming, Music & Creator/Subscription
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "tiktok.com": "TikTok",
    "vimeo.com": "Vimeo",
    "dailymotion.com": "Dailymotion",
    "twitch.tv": "Twitch",
    "kick.com": "Kick",
    "rumble.com": "Rumble",
    "odysee.com": "Odysee",
    "bitchute.com": "BitChute",
    "dlive.tv": "DLive",
    "trovo.live": "Trovo",
    "bilibili.com": "Bilibili",
    "nicovideo.jp": "Niconico",
    "onlyfans.com": "OnlyFans",
    "fansly.com": "Fansly",
    "patreon.com": "Patreon",
    "ko-fi.com": "Ko-fi",
    "buymeacoffee.com": "Buy Me a Coffee",
    "gumroad.com": "Gumroad",
    "fanbox.cc": "FANBOX",
    "fantia.jp": "Fantia",
    "boosty.to": "Boosty",
    "loyalfans.com": "LoyalFans",
    "manyvids.com": "ManyVids",
    "clips4sale.com": "Clips4Sale",
    "iwantclips.com": "IWantClips",
    "chaturbate.com": "Chaturbate",
    "myfreecams.com": "MyFreeCams",
    "cam4.com": "Cam4",
    "stripchat.com": "Stripchat",
    "bongacams.com": "BongaCams",
    "soundcloud.com": "SoundCloud",
    "bandcamp.com": "Bandcamp",
    "mixcloud.com": "Mixcloud",
    "audiomack.com": "Audiomack",
    "spotify.com": "Spotify",
    "open.spotify.com": "Spotify",
    "tidal.com": "TIDAL",
    "last.fm": "Last.fm",
    "genius.com": "Genius",
    "reverbnation.com": "ReverbNation",
    "discogs.com": "Discogs",
    "rateyourmusic.com": "Rate Your Music",
    "musescore.com": "MuseScore",
    "podbean.com": "Podbean",
    "spreaker.com": "Spreaker",
    # Professional, Career & Academic
    "linkedin.com": "LinkedIn",
    "xing.com": "XING",
    "angel.co": "Wellfound",
    "wellfound.com": "Wellfound",
    "crunchbase.com": "Crunchbase",
    "f6s.com": "F6S",
    "producthunt.com": "Product Hunt",
    "indiehackers.com": "Indie Hackers",
    "upwork.com": "Upwork",
    "fiverr.com": "Fiverr",
    "freelancer.com": "Freelancer",
    "toptal.com": "Toptal",
    "contra.com": "Contra",
    "polywork.com": "Polywork",
    "glassdoor.com": "Glassdoor",
    "indeed.com": "Indeed",
    "researchgate.net": "ResearchGate",
    "academia.edu": "Academia.edu",
    "orcid.org": "ORCID",
    "scholar.google.com": "Google Scholar",
    "speakerdeck.com": "Speaker Deck",
    "slideshare.net": "SlideShare",
    # Dating & Lifestyle
    "tinder.com": "Tinder",
    "bumble.com": "Bumble",
    "hinge.co": "Hinge",
    "okcupid.com": "OkCupid",
    "pof.com": "Plenty of Fish",
    "match.com": "Match",
    "badoo.com": "Badoo",
    "tagged.com": "Tagged",
    "meetme.com": "MeetMe",
    "skout.com": "Skout",
    "feeld.co": "Feeld",
    "grindr.com": "Grindr",
    "scruff.com": "SCRUFF",
    "her.app": "HER",
    "zoosk.com": "Zoosk",
    "eharmony.com": "eharmony",
    "seeking.com": "Seeking",
    "fetlife.com": "FetLife",
    "couchsurfing.com": "Couchsurfing",
    "meetup.com": "Meetup",
    "strava.com": "Strava",
    "komoot.com": "Komoot",
    "alltrails.com": "AllTrails",
    "geocaching.com": "Geocaching",
    "inaturalist.org": "iNaturalist",
    "untappd.com": "Untappd",
    # Gaming & Esports
    "steamcommunity.com": "Steam",
    "steampowered.com": "Steam",
    "xboxgamertag.com": "Xbox",
    "psnprofiles.com": "PSNProfiles",
    "epicgames.com": "Epic Games",
    "roblox.com": "Roblox",
    "namemc.com": "NameMC",
    "chess.com": "Chess.com",
    "lichess.org": "Lichess",
    "faceit.com": "FACEIT",
    "tracker.gg": "Tracker.gg",
    "op.gg": "OP.GG",
    "dotabuff.com": "Dotabuff",
    "opendota.com": "OpenDota",
    "osu.ppy.sh": "osu!",
    "speedrun.com": "Speedrun.com",
    "itch.io": "itch.io",
    "gamejolt.com": "Game Jolt",
    "backloggd.com": "Backloggd",
    "howlongtobeat.com": "HowLongToBeat",
    "boardgamegeek.com": "BoardGameGeek",
    "nexusmods.com": "Nexus Mods",
    "modrinth.com": "Modrinth",
    "curseforge.com": "CurseForge",
    "kongregate.com": "Kongregate",
    # Forums, Media, Books & Communities
    "reddit.com": "Reddit",
    "old.reddit.com": "Reddit",
    "stackexchange.com": "Stack Exchange",
    "stackoverflow.com": "Stack Overflow",
    "superuser.com": "Super User",
    "serverfault.com": "Server Fault",
    "askubuntu.com": "Ask Ubuntu",
    "news.ycombinator.com": "Hacker News",
    "lobste.rs": "Lobsters",
    "lemmy.world": "Lemmy",
    "kbin.social": "kbin",
    "resetera.com": "ResetEra",
    "imdb.com": "IMDb",
    "letterboxd.com": "Letterboxd",
    "trakt.tv": "Trakt",
    "myanimelist.net": "MyAnimeList",
    "anilist.co": "AniList",
    "kitsu.io": "Kitsu",
    "goodreads.com": "Goodreads",
    "app.thestorygraph.com": "StoryGraph",
    "librarything.com": "LibraryThing",
    "wattpad.com": "Wattpad",
    "archiveofourown.org": "AO3",
    "fanfiction.net": "FanFiction",
    "yelp.com": "Yelp",
    "tripadvisor.com": "TripAdvisor",
    "foursquare.com": "Foursquare",
    "discogs.com": "Discogs",
    "ebay.com": "eBay",
    "etsy.com": "Etsy",
    "poshmark.com": "Poshmark",
    "depop.com": "Depop",
    "mercari.com": "Mercari",
    "grailed.com": "Grailed",
    # Developer, Tech, Security & Web3
    "github.com": "GitHub",
    "github.io": "GitHub Pages",
    "gist.github.com": "GitHub Gist",
    "gitlab.com": "GitLab",
    "bitbucket.org": "Bitbucket",
    "codeberg.org": "Codeberg",
    "sourcehut.org": "sourcehut",
    "sr.ht": "sourcehut",
    "codepen.io": "CodePen",
    "jsfiddle.net": "JSFiddle",
    "replit.com": "Replit",
    "glitch.com": "Glitch",
    "codesandbox.io": "CodeSandbox",
    "stackblitz.com": "StackBlitz",
    "kaggle.com": "Kaggle",
    "huggingface.co": "Hugging Face",
    "wandb.ai": "Weights & Biases",
    "npmjs.com": "npm",
    "pypi.org": "PyPI",
    "crates.io": "crates.io",
    "rubygems.org": "RubyGems",
    "hub.docker.com": "Docker Hub",
    "packagist.org": "Packagist",
    "nuget.org": "NuGet",
    "dev.to": "DEV Community",
    "hashnode.dev": "Hashnode",
    "hashnode.com": "Hashnode",
    "hackernoon.com": "HackerNoon",
    "habr.com": "Habr",
    "qiita.com": "Qiita",
    "zenn.dev": "Zenn",
    "keybase.io": "Keybase",
    "hackerone.com": "HackerOne",
    "bugcrowd.com": "Bugcrowd",
    "tryhackme.com": "TryHackMe",
    "hackthebox.com": "Hack The Box",
    "ctftime.org": "CTFtime",
    "opensea.io": "OpenSea",
    "rarible.com": "Rarible",
    "foundation.app": "Foundation",
    "zora.co": "Zora",
    "mirror.xyz": "Mirror.xyz",
}

IGNORED_SUBDOMAINS = {
    "www", "m", "mobile", "old", "new", "api", "cdn", "static", "media",
    "images", "img", "app", "blog", "shop", "store", "help", "support",
    "docs", "status", "auth", "login", "accounts", "account", "mail",
    "en", "de", "fr", "es", "pt", "jp", "uk", "us", "ca", "au", "ru",
    "l", "lm", "web", "open", "play", "music", "studio", "create",
    "creators", "business", "ads", "developers", "dev", "news",
}

USERNAME_PREFIX_SEGMENTS = {
    "in", "u", "user", "users", "profile", "profiles", "people",
    "c", "channel", "member", "members", "author", "authors",
    "creator", "creators", "artist", "artists", "id", "pub",
}

IGNORED_PATH_SEGMENTS = {
    "explore", "search", "watch", "p", "post", "posts", "status", "reel",
    "reels", "stories", "story", "pin", "pins", "board", "boards", "tag",
    "tags", "hashtag", "hashtags", "topic", "topics", "category",
    "categories", "about", "help", "login", "signin", "signup", "register",
    "share", "intent", "home", "feed", "videos", "video", "photos", "photo",
    "images", "shop", "store", "marketplace", "groups", "group", "events",
    "event", "pages", "page", "jobs", "company", "companies", "school",
    "directory", "settings", "privacy", "terms", "legal", "contact", "faq",
    "blog", "news", "press", "api", "oauth", "embed", "widget", "trending",
    "discover", "popular", "live", "shorts", "playlists", "playlist",
    "album", "albums", "track", "tracks", "song", "songs", "games", "game",
    "app", "apps", "download", "pricing", "pro", "premium", "subscribe",
    "checkout", "cart", "wiki", "r", "comments", "submit", "account",
}

IGNORED_FILE_SUFFIXES = (
    ".html", ".htm", ".php", ".aspx", ".jsp", ".json", ".xml",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".css", ".js",
)


def _valid_username(candidate: str) -> str | None:
    if not candidate:
        return None
    cand = candidate.strip().lstrip("@")
    lower = cand.lower()
    if lower in IGNORED_PATH_SEGMENTS or lower in USERNAME_PREFIX_SEGMENTS:
        return None
    if lower.endswith(IGNORED_FILE_SUFFIXES):
        return None
    if not USERNAME_REGEX.match(cand):
        return None
    return cand


def extract_username_from_url(url: str) -> str | None:
    """Extracts a likely social username from a subdomain or path-prefix URL on known domains."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return None

    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        return None

    matched_domain = None
    for domain in sorted(SOCIAL_DOMAINS.keys(), key=len, reverse=True):
        if host == domain or host.endswith(f".{domain}"):
            matched_domain = domain
            break

    if not matched_domain:
        return None

    # 1. Subdomain username (e.g., alice.tumblr.com, alice.substack.com)
    if host != matched_domain:
        sub = host[: -(len(matched_domain) + 1)]
        first_sub = sub.split(".")[0]
        if first_sub and first_sub not in IGNORED_SUBDOMAINS:
            valid = _valid_username(first_sub)
            if valid:
                return valid

    # 2. Path-prefix or @handle username (e.g., /@alice, /in/alice, /user/alice, /alice)
    parts = [urllib.parse.unquote(p) for p in parsed.path.strip("/").split("/") if p]
    if not parts:
        return None

    first = parts[0]
    if first.startswith("@"):
        return _valid_username(first)

    if first.lower() in USERNAME_PREFIX_SEGMENTS:
        if len(parts) >= 2:
            return _valid_username(parts[1])
        return None

    if first.lower() in IGNORED_PATH_SEGMENTS:
        return None

    return _valid_username(first)


def download_image_as_cv2(url, timeout=6):
    """Downloads an image from a URL and converts it to OpenCV BGR format."""
    try:
        resp = SESSION.get(url, timeout=timeout)
        if resp.status_code != 200:
            return None
        pil_image = Image.open(io.BytesIO(resp.content)).convert("RGB")
        img_np = np.array(pil_image)
        return cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def get_largest_face_embedding(img_bgr, min_det_score=0.75):
    """Detects faces above min_det_score and extracts the normalized 512-d vector for the largest face."""
    if img_bgr is None:
        return None
    faces = face_app.get(img_bgr)
    if not faces:
        return None

    confident_faces = [
        f for f in faces if float(getattr(f, "det_score", 0.0)) >= min_det_score
    ]
    if not confident_faces:
        return None

    largest_face = max(
        confident_faces,
        key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
    )
    embedding = largest_face.embedding
    norm = np.linalg.norm(embedding)
    if norm == 0:
        return None
    return embedding / norm


def compare_candidate(candidate_url, source_embedding):
    """Downloads candidate thumbnail, extracts face embedding, and returns similarity score."""
    cand_img = download_image_as_cv2(candidate_url, timeout=5)
    cand_embedding = get_largest_face_embedding(cand_img)

    if cand_embedding is None:
        return {
            "thumbnail_url": candidate_url,
            "face_detected": False,
            "similarity_score": 0.0,
            "tier": "none",
        }

    cos_sim = float(np.dot(source_embedding, cand_embedding))
    percentage = round(max(0.0, min(100.0, cos_sim * 100)), 1)

    if percentage >= 86.0:
        tier = "high"
    elif percentage >= 76.0:
        tier = "medium"
    else:
        tier = "low"

    return {
        "thumbnail_url": candidate_url,
        "face_detected": True,
        "similarity_score": percentage,
        "tier": tier,
    }


def _run_sherlock(username: str):
    """Runs Sherlock CLI for a single username and returns claimed profiles."""
    profiles = []
    warnings = []
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = os.path.join(tmpdir, f"{username}.csv")
        try:
            subprocess.run(
                ["sherlock", username, "--folderoutput", tmpdir, "--csv", "--timeout", "5"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=25,
            )
            if os.path.exists(csv_path):
                with open(csv_path, "r", encoding="utf-8", errors="ignore") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        if row.get("response_status") == "Claimed":
                            url = (row.get("site_url_user") or "").strip()
                            if not url:
                                continue
                            profiles.append({
                                "platform": (row.get("site_name") or "Unknown").strip(),
                                "username": username,
                                "url": url,
                                "status": "claimed",
                                "engine": "sherlock",
                            })
        except subprocess.TimeoutExpired:
            warnings.append(f"Sherlock timed out for @{username}; partial results omitted.")
        except Exception as exc:
            warnings.append(f"Sherlock failed for @{username}: {exc}")
    return profiles, warnings


def _parse_maigret_report(payload, username: str):
    """Normalizes Maigret --json simple output across dict-by-site and matches-list schemas."""
    profiles = []

    def add_entry(site_name: str, entry: dict):
        if not isinstance(entry, dict):
            return
        url = (entry.get("url_user") or entry.get("url") or "").strip()
        if not url:
            return

        raw_status = entry.get("status")
        ids_data = entry.get("ids") or {}
        if isinstance(raw_status, dict):
            status_val = str(raw_status.get("status") or "").lower()
            if not ids_data and isinstance(raw_status.get("ids"), dict):
                ids_data = raw_status.get("ids") or {}
        else:
            status_val = str(raw_status or "").lower()

        if status_val not in ("claimed", "found", "true"):
            return

        metadata = {}
        if isinstance(ids_data, dict):
            for k, v in ids_data.items():
                if v not in (None, "", [], {}):
                    metadata[str(k)] = v

        profile = {
            "platform": (entry.get("site") or site_name or "Unknown").strip(),
            "username": username,
            "url": url,
            "status": "claimed",
            "engine": "maigret",
        }
        if metadata:
            profile["profile_metadata"] = metadata
        profiles.append(profile)

    if isinstance(payload, dict):
        if isinstance(payload.get("matches"), list):
            for item in payload["matches"]:
                if isinstance(item, dict):
                    add_entry(str(item.get("site") or ""), item)
        else:
            for site_name, entry in payload.items():
                if site_name in ("query_username", "not_found", "disabled"):
                    continue
                if isinstance(entry, dict):
                    add_entry(str(site_name), entry)
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                add_entry(str(item.get("site") or ""), item)

    return profiles


def _run_maigret(username: str, scan_mode: str):
    """Runs Maigret CLI for a single username and returns claimed profiles + metadata."""
    profiles = []
    warnings = []
    with tempfile.TemporaryDirectory() as tmpdir:
        cmd = [
            "maigret",
            username,
            "--folderoutput",
            tmpdir,
            "--json",
            "simple",
            "--no-autoupdate",
            "-n",
            "150",
            "--timeout",
            "5",
        ]
        if scan_mode != "fast":
            cmd.append("-a")

        try:
            subprocess.run(
                cmd,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=45,
            )
        except subprocess.TimeoutExpired:
            warnings.append(f"Maigret timed out for @{username}; using any partial results.")
        except Exception as exc:
            warnings.append(f"Maigret failed for @{username}: {exc}")

        json_files = glob.glob(os.path.join(tmpdir, "*.json"))
        for jf in json_files:
            try:
                with open(jf, "r", encoding="utf-8", errors="ignore") as f:
                    payload = json.load(f)
                profiles.extend(_parse_maigret_report(payload, username))
            except Exception as exc:
                warnings.append(f"Failed parsing Maigret output for @{username}: {exc}")

    return profiles, warnings


def _merge_profiles(raw_profiles):
    """Deduplicates claimed profiles by normalized URL and merges Maigret profile_metadata."""
    merged = {}
    seen_platform_user = {}

    for p in raw_profiles:
        url = (p.get("url") or "").strip()
        if not url:
            continue
        norm_url = url.rstrip("/").lower()
        platform = (p.get("platform") or "Unknown").strip()
        username = p.get("username") or ""
        pu_key = (platform.lower(), username.lower(), norm_url)

        existing_key = norm_url if norm_url in merged else seen_platform_user.get((platform.lower(), username.lower()))
        if existing_key and existing_key in merged:
            target = merged[existing_key]
            sources = set(target.get("engines") or [])
            if p.get("engine"):
                sources.add(p["engine"])
            target["engines"] = sorted(sources)
            if p.get("profile_metadata"):
                meta = dict(target.get("profile_metadata") or {})
                meta.update(p["profile_metadata"])
                target["profile_metadata"] = meta
            continue

        entry = {
            "platform": platform,
            "username": username,
            "url": url,
            "status": "claimed",
            "engines": [p["engine"]] if p.get("engine") else [],
        }
        if p.get("profile_metadata"):
            entry["profile_metadata"] = dict(p["profile_metadata"])

        merged[norm_url] = entry
        if platform and username:
            seen_platform_user[(platform.lower(), username.lower())] = norm_url
        else:
            seen_platform_user[pu_key] = norm_url

    result = list(merged.values())
    result.sort(key=lambda item: (item["platform"].lower(), item["username"].lower(), item["url"]))
    return result


@app.route("/", methods=["GET"])
def health_check():
    return jsonify({
        "status": "healthy",
        "service": "mirrorly-worker",
        "biometrics": True,
        "model": "antelopev2",
        "engines": ["sherlock", "maigret"],
    })


# ==========================================
# 1. BIOMETRIC FACIAL RECOGNITION ENDPOINT
# ==========================================
@app.route("/verify-face", methods=["POST"])
def verify_face():
    """
    Accepts:
    {
      "source_image_url": "https://...",
      "candidate_urls": ["https://thumb1.jpg", "https://thumb2.jpg", ...]
    }
    """
    data = request.get_json(silent=True) or {}
    source_url = data.get("source_image_url")
    candidate_urls = data.get("candidate_urls", [])

    if not source_url:
        return jsonify({"error": "source_image_url is required"}), 400

    source_img = download_image_as_cv2(source_url, timeout=10)
    source_embedding = get_largest_face_embedding(source_img)

    if source_embedding is None:
        return jsonify({
            "face_detected": False,
            "error": "No face could be identified in the uploaded image.",
            "matches": [],
        }), 200

    results = []
    candidates_to_process = candidate_urls[:30]

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(compare_candidate, url, source_embedding): url
            for url in candidates_to_process
        }
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception:
                pass

    results.sort(key=lambda m: m["similarity_score"], reverse=True)

    return jsonify({
        "face_detected": True,
        "total_processed": len(results),
        "matches": results,
    })


# ==========================================
# 2. SHERLOCK + MAIGRET OSINT ENRICHMENT
# ==========================================
@app.route("/enrich", methods=["POST"])
def enrich():
    """
    Accepts:
    { "urls": ["https://site1.com", "https://site2.com"], "scan_mode": "full" | "fast" }
    Returns scraped emails, usernames, claimed social profiles, warnings, and total_profiles_found.
    """
    data = request.get_json(silent=True) or {}
    urls = data.get("urls", [])
    scan_mode = str(data.get("scan_mode") or "full").strip().lower()

    emails = set()
    usernames = set()

    for seed_uname in data.get("usernames") or []:
        if isinstance(seed_uname, str):
            valid = _valid_username(seed_uname)
            if valid:
                usernames.add(valid)

    for url in urls[:10]:
        if not isinstance(url, str):
            continue
        direct_uname = extract_username_from_url(url)
        if direct_uname:
            usernames.add(direct_uname)

        try:
            resp = SESSION.get(url, timeout=6)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for match in EMAIL_REGEX.findall(resp.text):
                    if not match.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif")):
                        emails.add(match.lower())

                for a in soup.find_all("a", href=True):
                    href = urllib.parse.urljoin(url, a["href"])
                    extracted = extract_username_from_url(href)
                    if extracted:
                        usernames.add(extracted)
        except Exception:
            continue

    raw_profiles = []
    warnings = []
    target_usernames = sorted(usernames)[:2]

    if target_usernames:
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = []
            for uname in target_usernames:
                futures.append(executor.submit(_run_sherlock, uname))
                futures.append(executor.submit(_run_maigret, uname, scan_mode))

            for future in as_completed(futures):
                try:
                    found_profiles, engine_warnings = future.result()
                    raw_profiles.extend(found_profiles)
                    warnings.extend(engine_warnings)
                except Exception as exc:
                    warnings.append(f"Enrichment worker error: {exc}")

    social_profiles = _merge_profiles(raw_profiles)

    return jsonify({
        "emails": sorted(emails),
        "usernames": sorted(usernames),
        "social_profiles": social_profiles,
        "total_profiles_found": len(social_profiles),
        "warnings": warnings,
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
