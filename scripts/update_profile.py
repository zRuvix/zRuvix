"""Generate the profile card and top three language icons from public APIs."""
import base64
import collections
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape, quoteattr
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
USER_ID = "1452582810421559306"
GITHUB_USER = "zRuvix"
DISCORD_API = f"https://api.decord.gg/v1/users/{USER_ID}"
DISCORD_CDN = "https://cdn.discordapp.com"
GITHUB_API = "https://api.github.com"
DEVICON = "https://cdn.jsdelivr.net/gh/devicons/devicon@v2.18.0"
FONT = "-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif"


def fetch(url, *, github=False):
    headers = {"User-Agent": "zRuvix-profile-readme", "Accept": "*/*"}
    if github:
        if not url.startswith(GITHUB_API + "/"):
            raise ValueError("Unexpected GitHub API URL")
        headers["Accept"] = "application/vnd.github+json"
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request(url, headers=headers), timeout=25) as response:
        data = response.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError("Unexpectedly large API response")
    return data


def json_get(url, **kw):
    return json.loads(fetch(url, **kw))


def data_uri(data, mime):
    return "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")


def svg_open(width, height, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:xlink="http://www.w3.org/1999/xlink" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img">'
            f'<title>{escape(title)}</title>')


def image_tag(data, mime, x, y, size, clip=""):
    href = data_uri(data, mime)
    attr = f' clip-path="url(#{clip})"' if clip else ""
    return (f'<image x="{x}" y="{y}" width="{size}" height="{size}"'
            f' xlink:href="{href}"{attr}/>')


def short_name(value, size=24):
    return " ".join(str(value or "").split())[:size]


def make_discord_card(user, status, avatar=None, decoration=None):
    name = short_name(user.get("global_name") or user.get("display_name")
                      or user.get("username"), 23) or "Bhaskar"
    handle = short_name(user.get("username"), 25) or "wbhaskar"
    status_name, color = {
        "online": ("Online", "#23a55a"),
        "idle": ("Idle", "#f0b232"),
        "dnd": ("Do not disturb", "#f23f42"),
        "offline": ("Offline", "#80848e"),
    }.get(status, ("Presence unavailable", "#80848e"))
    # Compact Discord-dark card with a squircle avatar and equipped decoration.
    avatar_outline = "M37 25 H79 Q95 25 95 41 V79 Q95 95 79 95 H37 Q21 95 21 79 V41 Q21 25 37 25 Z"
    pieces = [
        svg_open(380, 120, f"{name} (@{handle}) — {status_name}"),
        f'<defs><clipPath id="avatar"><path d="{avatar_outline}"/></clipPath></defs>',
        '<rect x="0.5" y="0.5" width="379" height="119" rx="14" fill="#2b2d31" stroke="#42454c"/>',
        f'<path d="{avatar_outline}" fill="#1e1f22"/>',
    ]
    if avatar:
        pieces.append(image_tag(avatar, "image/png", 21, 23, 74, "avatar"))
    else:
        pieces.append('<text x="58" y="69" text-anchor="middle" font-size="26" fill="#dbdee1">B</text>')
    if decoration:
        pieces.append(image_tag(decoration, "image/png", 11, 13, 94))
    pieces.extend([
        f'<text x="119" y="38" font-size="20" font-weight="700" fill="#f2f3f5">{escape(name)}</text>',
        f'<text x="119" y="59" font-size="13" fill="#b5bac1">@{escape(handle)}</text>',
        f'<circle cx="125" cy="86" r="5" fill="{color}"/>',
        f'<text x="137" y="90" font-size="13" fill="#dbdee1">{escape(status_name)}</text>',
        '</svg>',
    ])
    # Inherit a cross-platform font without relying on remote fonts.
    return "".join(pieces).replace(' role="img">', f' role="img" font-family={quoteattr(FONT)}>', 1)


def discord_card():
    response = json_get(DISCORD_API)
    if response.get("success") is not True:
        raise RuntimeError("DeCord API did not return a successful response")
    data = response["data"]
    user = data["discord_user"]
    if str(user.get("id")) != USER_ID:
        raise ValueError("Unexpected Discord account ID")
    avatar_hash = user.get("avatar")
    avatar = None
    if avatar_hash:
        avatar = fetch(f"{DISCORD_CDN}/avatars/{USER_ID}/{quote(avatar_hash, safe='')}.png?size=128")
        if not avatar.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Discord returned a non-PNG avatar")
    decoration = None
    asset = (user.get("avatar_decoration_data") or {}).get("asset")
    if asset:
        decoration = fetch(f"{DISCORD_CDN}/avatar-decoration-presets/{quote(asset, safe='')}.png?size=128&passthrough=true")
        if not decoration.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Discord returned a non-PNG avatar decoration")
    return make_discord_card(user, data.get("discord_status"), avatar, decoration)


def top_languages():
    counts = collections.Counter()
    page = 1
    while True:
        query = urlencode({"type": "owner", "per_page": 100, "page": page})
        repos = json_get(f"{GITHUB_API}/users/{GITHUB_USER}/repos?{query}", github=True)
        if not isinstance(repos, list):
            raise ValueError("Repository response was not a list")
        for repo in repos:
            if repo.get("fork") or repo.get("private"):
                continue
            if repo.get("owner", {}).get("login", "").lower() != GITHUB_USER.lower():
                continue
            # Exclude the profile README automation itself from language rankings.
            if repo["name"].lower() == GITHUB_USER.lower():
                continue
            name = quote(repo["name"], safe="")
            langs = json_get(f"{GITHUB_API}/repos/{GITHUB_USER}/{name}/languages", github=True)
            if not isinstance(langs, dict):
                raise ValueError("Language response was not an object")
            for lang, count in langs.items():
                if isinstance(count, int) and count > 0:
                    counts[lang] += count
        if len(repos) < 100:
            break
        page += 1
    return [name for name, _ in sorted(counts.items(), key=lambda p: (-p[1], p[0].casefold()))[:3]]


ALIASES = {"c++": "cplusplus", "c#": "csharp", "f#": "fsharp", "html": "html5",
           "css": "css3", "shell": "bash", "objective-c": "objectivec",
           "visual basic .net": "visualbasic", "jupyter notebook": "jupyter",
           "assembly": "assembly", "vue": "vuejs", "dockerfile": "docker",
           "makefile": "cmake", "tex": "latex", "typescript": "typescript",
           "javascript": "javascript", "go": "go", "rust": "rust"}


def get_icon(lang):
    key = ALIASES.get(lang.lower(), re.sub(r"[^a-z0-9]", "", lang.lower()))
    if not key:
        return None
    # Prefer the official full-color logo; fall back to available variants.
    for variant in ("original", "original-wordmark", "plain", "plain-wordmark"):
        try:
            data = fetch(f"{DEVICON}/icons/{key}/{key}-{variant}.svg")
            root = ET.fromstring(data)
            if root.tag.endswith("svg"):
                return data
        except Exception:
            continue
    return None


def make_languages_card(langs, icons):
    width = 210
    parts = [svg_open(width, 76, "Most used languages: " + ", ".join(langs))]
    if not langs:
        parts.append('<text x="105" y="40" fill="#8b949e" font-family="Arial,sans-serif" font-size="12" text-anchor="middle">No public language data</text>')
    for i, lang in enumerate(langs):
        cx = 105 + (i - (len(langs) - 1) / 2) * 70
        icon = icons.get(lang)
        if icon:
            parts.append(image_tag(icon, "image/svg+xml", cx - 23, 3, 46))
        else:
            label = escape(lang[:3].upper())
            parts.append(f'<rect x="{cx-23}" y="3" width="46" height="46" rx="9" fill="#f0dfc7"/><text x="{cx}" y="30" text-anchor="middle" font-family="Arial,sans-serif" font-size="13" font-weight="bold" fill="#513b2a">{label}</text>')
        parts.append(f'<text x="{cx}" y="67" text-anchor="middle" font-family="Arial,sans-serif" font-size="10" fill="#87909b">{escape(lang[:18])}</text>')
    parts.append('</svg>')
    return "".join(parts)


def languages_card():
    langs = top_languages()
    return make_languages_card(langs, {lang: get_icon(lang) for lang in langs})


def write_if_changed(path, svg):
    ET.fromstring(svg)
    content = svg + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8")


def main():
    ASSETS.mkdir(exist_ok=True)
    failed = []
    for name, gen in (("discord", discord_card), ("languages", languages_card)):
        try:
            write_if_changed(ASSETS / f"{name}.svg", gen())
            print(f"Updated {name}")
        except Exception as exc:
            failed.append(name)
            print(f"Could not refresh {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
