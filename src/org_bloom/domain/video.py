"""Videos shown in the page: `{{video URL}}` (Logseq), `[[video URL]]` and a
bare `[[URL]]` (Orgamnesia) become an embedded player when the URL is a
YouTube, Vimeo, Dailymotion, Twitch or Framatube video, or a .mp4/.webm/.ogv file."""

import re
from html import escape
from pathlib import PurePosixPath
from urllib.parse import parse_qs, quote, urlencode, urlsplit

# Files the browser plays itself, in a <video> player.
VIDEO_FILE_EXTENSIONS = frozenset({".mp4", ".webm", ".ogv"})

# t=90, t=90s, t=1m30s, t=1h2m3s
_DURATION = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$")

_IFRAME_ALLOW = (
    "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; "
    "picture-in-picture; web-share; fullscreen"
)


def _seconds(time: str) -> int:
    m = _DURATION.match(time)
    if not time or m is None:
        return 0
    hours, minutes, seconds = (int(part or 0) for part in m.groups())
    return hours * 3600 + minutes * 60 + seconds


def _iframe(src: str, title: str) -> str:
    """A player as wide as the text column (width and height only give the
    16:9 shape; the site CSS sizes it)."""
    return (
        f'<iframe class="video-embed" src="{escape(src)}" title="{title}" width="560" height="315" '
        'loading="lazy" referrerpolicy="strict-origin-when-cross-origin" '
        f'allow="{_IFRAME_ALLOW}" allowfullscreen></iframe>'
    )


def _split(url: str):
    """The parts of an http(s) URL, None for anything else."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    return parts


def _start(parts, *keys: str) -> int:
    """Start time in seconds from the query or the #fragment."""
    query, fragment = parse_qs(parts.query), parse_qs(parts.fragment)
    for source in (query, fragment):
        for key in keys:
            if key in source:
                return _seconds(source[key][0])
    return 0


def _segments(path: str) -> list[str]:
    return [s for s in path.split("/") if s]


# ── YouTube ──────────────────────────────────────────────────────────────────

_YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_YOUTUBE_HOSTS = frozenset({
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtube-nocookie.com", "www.youtube-nocookie.com",
})
# Paths that carry the id themselves: /embed/ID, /shorts/ID, /live/ID, /v/ID.
_YOUTUBE_ID_PATH = re.compile(r"^/(?:embed|shorts|live|v)/([^/?#]+)")


def youtube_id(url: str) -> tuple[str, int] | None:
    """(video id, start in seconds) of a YouTube video URL, None for any other
    URL. youtube.com/watch?v=…, youtu.be/…, /shorts/, /live/ and /embed/ are
    understood, with their t= or start= time."""
    parts = _split(url)
    if parts is None:
        return None
    host = (parts.hostname or "").lower()
    if host == "youtu.be":
        video = parts.path.strip("/")
    elif host in _YOUTUBE_HOSTS:
        m = _YOUTUBE_ID_PATH.match(parts.path)
        video = m.group(1) if m else (parse_qs(parts.query).get("v") or [""])[0]
    else:
        return None
    if not _YOUTUBE_ID.fullmatch(video):
        return None
    return video, _start(parts, "t", "start")


def youtube_embed(url: str) -> str | None:
    """The privacy-enhanced YouTube player (no cookie until the reader presses
    play) for a YouTube video URL, None for any other URL."""
    found = youtube_id(url)
    if found is None:
        return None
    video, start = found
    src = "https://www.youtube-nocookie.com/embed/" + video + (f"?start={start}" if start else "")
    return _iframe(src, "YouTube video")


# ── Vimeo ────────────────────────────────────────────────────────────────────

_VIMEO_HOSTS = frozenset({"vimeo.com", "www.vimeo.com", "player.vimeo.com"})
# The secret part of an unlisted video's address: vimeo.com/ID/HASH.
_VIMEO_HASH = re.compile(r"[0-9a-f]{6,}")


def vimeo_embed(url: str) -> str | None:
    """vimeo.com/ID, vimeo.com/ID/HASH (unlisted), /channels/…/ID,
    /groups/…/videos/ID, /showcase/…/video/ID, player.vimeo.com/video/ID;
    #t=1m30s starts it there. Vimeo's do-not-track player."""
    parts = _split(url)
    if parts is None or (parts.hostname or "").lower() not in _VIMEO_HOSTS:
        return None
    segments = _segments(parts.path)
    numbers = [i for i, s in enumerate(segments) if s.isdigit()]
    if not numbers:
        return None
    i = numbers[-1]
    params = {"dnt": "1"}
    secret = parse_qs(parts.query).get("h", [""])[0]
    if not secret and i + 1 < len(segments) and _VIMEO_HASH.fullmatch(segments[i + 1]):
        secret = segments[i + 1]
    if secret:
        params["h"] = secret
    start = _start(parts, "t")
    src = f"https://player.vimeo.com/video/{segments[i]}?{urlencode(params)}" + (f"#t={start}s" if start else "")
    return _iframe(src, "Vimeo video")


# ── Dailymotion ──────────────────────────────────────────────────────────────

_DAILYMOTION_HOSTS = frozenset({"dailymotion.com", "www.dailymotion.com"})
_DAILYMOTION_ID = re.compile(r"[A-Za-z0-9]+")


def dailymotion_embed(url: str) -> str | None:
    """dailymotion.com/video/ID (old addresses: ID_title), /embed/video/ID,
    dai.ly/ID; ?start=90 starts it there."""
    parts = _split(url)
    if parts is None:
        return None
    host = (parts.hostname or "").lower()
    segments = _segments(parts.path)
    if host == "dai.ly" and len(segments) == 1:
        video = segments[0]
    elif host in _DAILYMOTION_HOSTS and "video" in segments[:2] and segments[-1] != "video":
        video = segments[segments.index("video") + 1].split("_")[0]
    else:
        return None
    if not _DAILYMOTION_ID.fullmatch(video):
        return None
    start = _start(parts, "start", "t")
    src = f"https://www.dailymotion.com/embed/video/{video}" + (f"?start={start}" if start else "")
    return _iframe(src, "Dailymotion video")


# ── Twitch ───────────────────────────────────────────────────────────────────

_TWITCH_HOSTS = frozenset({"twitch.tv", "www.twitch.tv", "m.twitch.tv"})
_TWITCH_SLUG = re.compile(r"[A-Za-z0-9_-]+")


def twitch_embed(url: str, parents: tuple[str, ...] = ()) -> str | None:
    """A past broadcast (twitch.tv/videos/ID, ?t=1h2m3s starts it there) or a
    clip (twitch.tv/CHANNEL/clip/SLUG, clips.twitch.tv/SLUG). A channel's
    page stays a link. Twitch only plays on the domains named as `parents`."""
    parts = _split(url)
    if parts is None:
        return None
    host = (parts.hostname or "").lower()
    segments = _segments(parts.path)
    params: list[tuple[str, str]] = []
    if host == "clips.twitch.tv" and len(segments) == 1 and segments[0] != "embed":
        base, params = "https://clips.twitch.tv/embed", [("clip", segments[0])]
    elif host in _TWITCH_HOSTS and len(segments) == 3 and segments[1] == "clip":
        base, params = "https://clips.twitch.tv/embed", [("clip", segments[2])]
    elif host in _TWITCH_HOSTS and len(segments) == 2 and segments[0] == "videos" and segments[1].isdigit():
        base, params = "https://player.twitch.tv/", [("video", segments[1])]
        if start := _start(parts, "t"):
            h, rest = divmod(start, 3600)
            params.append(("time", f"{h}h{rest // 60}m{rest % 60}s"))
    else:
        return None
    if not _TWITCH_SLUG.fullmatch(params[0][1]):
        return None
    params += [("parent", p) for p in parents] + [("autoplay", "false")]
    return _iframe(f"{base}?{urlencode(params)}", "Twitch video")


# ── Framatube (PeerTube) ─────────────────────────────────────────────────────

# PeerTube sites whose /w/… addresses are videos. Others could be added here.
_PEERTUBE_HOSTS = frozenset({"framatube.org"})
_PEERTUBE_ID = re.compile(r"[A-Za-z0-9-]+")


def peertube_embed(url: str) -> str | None:
    """framatube.org/w/ID, /videos/watch/UUID, /videos/embed/ID; playlists
    /w/p/ID, /videos/watch/playlist/UUID. ?start=1m30s (or t=) starts it there."""
    parts = _split(url)
    if parts is None:
        return None
    host = (parts.hostname or "").lower()
    if host not in _PEERTUBE_HOSTS:
        return None
    segments = _segments(parts.path)
    if segments[:2] == ["w", "p"] and len(segments) == 3:
        kind, ident = "video-playlists", segments[2]
    elif segments[:3] == ["videos", "watch", "playlist"] and len(segments) == 4:
        kind, ident = "video-playlists", segments[3]
    elif segments[:1] == ["w"] and len(segments) == 2:
        kind, ident = "videos", segments[1]
    elif segments[:2] in (["videos", "watch"], ["videos", "embed"]) and len(segments) == 3:
        kind, ident = "videos", segments[2]
    else:
        return None
    if not _PEERTUBE_ID.fullmatch(ident):
        return None
    start = _start(parts, "start", "t")
    src = f"https://{host}/{kind}/embed/{ident}" + (f"?start={start}s" if start else "")
    return _iframe(src, "Framatube video")


# ── Video files ──────────────────────────────────────────────────────────────


def is_video_file(path: str) -> bool:
    """A .mp4, .webm or .ogv file (a path, or a URL whose path ends so)."""
    return PurePosixPath(urlsplit(path).path).suffix.lower() in VIDEO_FILE_EXTENSIONS


def video_file_player(src: str) -> str:
    """The browser's own player for a .mp4/.webm/.ogv file, a link to it where it
    cannot play. `src` is a URL or a path in the site (quoted here)."""
    href = src if urlsplit(src).scheme else quote(src, safe="/#=&?:")
    name = escape(PurePosixPath(urlsplit(src).path).name)
    return (
        f'<video class="video-embed video-file" src="{escape(href)}" controls preload="metadata">'
        f'<a href="{escape(href)}">{name}</a></video>'
    )


# ── Any of them ──────────────────────────────────────────────────────────────


def video_embed(url: str, twitch_parents: tuple[str, ...] = ()) -> str | None:
    """The player of an online video URL (one of the sites above, or a
    .mp4/.webm file), None for any other URL."""
    if _split(url) is None:
        return None
    for embed in (youtube_embed, vimeo_embed, dailymotion_embed, peertube_embed):
        if (html := embed(url)) is not None:
            return html
    if (html := twitch_embed(url, twitch_parents)) is not None:
        return html
    if is_video_file(url):
        return video_file_player(url.strip())
    return None
