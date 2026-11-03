import pytest

from org_bloom.domain.video import youtube_embed, youtube_id

ID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={ID}",
    f"https://youtube.com/watch?feature=share&v={ID}",
    f"https://m.youtube.com/watch?v={ID}",
    f"http://youtu.be/{ID}",
    f"https://youtu.be/{ID}?si=abc",
    f"https://www.youtube.com/shorts/{ID}",
    f"https://www.youtube.com/live/{ID}",
    f"https://www.youtube.com/embed/{ID}",
    f"https://www.youtube-nocookie.com/embed/{ID}",
])
def test_youtube_urls(url):
    assert youtube_id(url) == (ID, 0)


@pytest.mark.parametrize("url, start", [
    (f"https://youtu.be/{ID}?t=42", 42),
    (f"https://youtu.be/{ID}?t=42s", 42),
    (f"https://www.youtube.com/watch?v={ID}&t=1m30s", 90),
    (f"https://www.youtube.com/watch?v={ID}&t=1h2m3s", 3723),
    (f"https://www.youtube.com/embed/{ID}?start=15", 15),
    (f"https://www.youtube.com/watch?v={ID}#t=20", 20),
    (f"https://youtu.be/{ID}?t=nonsense", 0),
])
def test_start_time(url, start):
    assert youtube_id(url) == (ID, start)


@pytest.mark.parametrize("url", [
    "https://vimeo.com/123456",
    "https://www.youtube.com/",
    "https://www.youtube.com/@channel",
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/playlist?list=PL123",
    f"ftp://youtu.be/{ID}",
    f"https://notyoutube.com/watch?v={ID}",
])
def test_not_a_video(url):
    assert youtube_id(url) is None
    assert youtube_embed(url) is None


def test_embed_uses_the_privacy_enhanced_player():
    html = youtube_embed(f"https://youtu.be/{ID}?t=90")
    assert f'src="https://www.youtube-nocookie.com/embed/{ID}?start=90"' in html
    assert 'class="video-embed"' in html
    assert "allowfullscreen" in html
    assert "@@" not in html  # safe inside an org @@html:…@@ snippet


# ── Other sites ──────────────────────────────────────────────────────────────

from org_bloom.domain.video import (  # noqa: E402
    dailymotion_embed, is_video_file, peertube_embed, twitch_embed, video_embed, vimeo_embed,
)


def _src(html: str | None) -> str | None:
    return None if html is None else html.split('src="', 1)[1].split('"', 1)[0].replace("&amp;", "&")


@pytest.mark.parametrize("url, src", [
    ("https://vimeo.com/76979871", "https://player.vimeo.com/video/76979871?dnt=1"),
    ("https://www.vimeo.com/76979871/abc123def0", "https://player.vimeo.com/video/76979871?dnt=1&h=abc123def0"),
    ("https://vimeo.com/channels/staffpicks/76979871", "https://player.vimeo.com/video/76979871?dnt=1"),
    ("https://vimeo.com/showcase/123/video/76979871", "https://player.vimeo.com/video/76979871?dnt=1"),
    ("https://player.vimeo.com/video/76979871?h=abc123", "https://player.vimeo.com/video/76979871?dnt=1&h=abc123"),
    ("https://vimeo.com/76979871#t=1m30s", "https://player.vimeo.com/video/76979871?dnt=1#t=90s"),
])
def test_vimeo(url, src):
    assert _src(vimeo_embed(url)) == src


@pytest.mark.parametrize("url, src", [
    ("https://www.dailymotion.com/video/x8abc12", "https://www.dailymotion.com/embed/video/x8abc12"),
    ("https://www.dailymotion.com/video/x7tgad0_my-title", "https://www.dailymotion.com/embed/video/x7tgad0"),
    ("https://dai.ly/x8abc12", "https://www.dailymotion.com/embed/video/x8abc12"),
    ("https://www.dailymotion.com/embed/video/x8abc12?start=42", "https://www.dailymotion.com/embed/video/x8abc12?start=42"),
])
def test_dailymotion(url, src):
    assert _src(dailymotion_embed(url)) == src


@pytest.mark.parametrize("url, src", [
    ("https://www.twitch.tv/videos/123456", "https://player.twitch.tv/?video=123456&parent=site.org&autoplay=false"),
    ("https://www.twitch.tv/videos/123456?t=1h2m3s",
     "https://player.twitch.tv/?video=123456&time=1h2m3s&parent=site.org&autoplay=false"),
    ("https://clips.twitch.tv/FunnyClip-abc", "https://clips.twitch.tv/embed?clip=FunnyClip-abc&parent=site.org&autoplay=false"),
    ("https://www.twitch.tv/somechannel/clip/FunnyClip-abc",
     "https://clips.twitch.tv/embed?clip=FunnyClip-abc&parent=site.org&autoplay=false"),
])
def test_twitch(url, src):
    assert _src(twitch_embed(url, ("site.org",))) == src


@pytest.mark.parametrize("url, src", [
    ("https://framatube.org/w/kkGMgK9ZtnKfYAgnEtQxbv", "https://framatube.org/videos/embed/kkGMgK9ZtnKfYAgnEtQxbv"),
    ("https://framatube.org/videos/watch/9c9de5e8-0a1e-484a-b099-e80766180a6d",
     "https://framatube.org/videos/embed/9c9de5e8-0a1e-484a-b099-e80766180a6d"),
    ("https://framatube.org/w/kkGMgK9ZtnKfYAgnEtQxbv?start=1m30s",
     "https://framatube.org/videos/embed/kkGMgK9ZtnKfYAgnEtQxbv?start=90s"),
    ("https://framatube.org/w/p/abcDEF123", "https://framatube.org/video-playlists/embed/abcDEF123"),
])
def test_framatube(url, src):
    assert _src(peertube_embed(url)) == src


@pytest.mark.parametrize("url", [
    "https://vimeo.com/",
    "https://vimeo.com/about",
    "https://www.dailymotion.com/",
    "https://www.dailymotion.com/somechannel",
    "https://www.twitch.tv/somechannel",
    "https://www.twitch.tv/directory",
    "https://framatube.org/",
    "https://framatube.org/about",
    "https://example.com/w/abc",
    "https://example.com/page",
    "https://example.com/video.mp4.html",
])
def test_not_a_known_video(url):
    assert video_embed(url, ("site.org",)) is None


def test_video_files():
    assert is_video_file("assets/clip.MP4")
    assert is_video_file("https://cdn.example.com/a.webm?x=1")
    assert not is_video_file("clip.mkv")
    html = video_embed("https://cdn.example.com/a b.mp4#t=10")
    assert html.startswith("<video ")
    assert 'controls preload="metadata"' in html
