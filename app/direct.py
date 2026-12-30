"""Bounded, exact arithmetic and verified recording credits for short text claims."""
import re
from fractions import Fraction
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit

from .context_notes import fold


def _value(side):
    tokens = iter(re.findall(r"[0-9]+(?:[.,][0-9]+)?|[^\s]", side))
    token = next(tokens, None)

    def take():
        nonlocal token
        current = token
        token = next(tokens, None)
        return current

    def atom():
        if token in ("+", "-"):
            return (1 if take() == "+" else -1) * atom()
        if token == "(":
            take()
            number = expression()
            if take() != ")":
                raise ValueError
            return number
        if not token or len(token) > 32 or not token[0].isdigit():
            raise ValueError
        return Fraction(take().replace(",", "."))

    def term():
        value = atom()
        while token in ("*", "/"):
            op = take()
            other = atom()
            value = value * other if op == "*" else value / other
        return value

    def expression():
        value = term()
        while token in ("+", "-"):
            op = take()
            other = term()
            value = value + other if op == "+" else value - other
        return value

    result = expression()
    if token is not None:
        raise ValueError
    return result


def arithmetic(text):
    if len(text) > 180:
        return None
    expr = re.sub(r"[.?!]$", "", text.strip()).translate(str.maketrans("×÷−", "*/-"))
    expr = re.sub(r"\s+(?:bằng|là)\s+", "=", expr, flags=re.I)
    if expr.count("=") != 1 or not re.fullmatch(r"[0-9=+*/(),.\s-]+", expr):
        return None
    left, right = expr.split("=")
    try:
        a, b = _value(left), _value(right)
    except ZeroDivisionError:
        return ("unverifiable", "Phép chia cho 0 không xác định.",
                "Hãy kiểm tra lại mẫu số trước khi so sánh hai vế.")
    except ValueError:
        return None
    correct = a == b
    return ("true" if correct else "false",
            f"{'Đúng' if correct else 'Sai'}. {left.strip()} = {a}.",
            f"Hai vế cùng bằng {a}." if correct else f"Vế trái bằng {a}, còn vế phải bằng {b}.")


RECORDING = (
    ("Apple Music · Cơn Mưa Ngang Qua", "https://music.apple.com/us/song/1710356051",
     "Cơn Mưa Ngang Qua - Song by Sơn Tùng M-TP"),
    ("Thanh Niên · Sơn Tùng biểu diễn Cơn mưa ngang qua",
     "https://thanhnien.vn/the-remix-son-tung-mang-con-mua-ngang-qua-tranh-tai-trong-liveshow-7-185647311.htm",
     "Sơn Tùng M-TP tiếp tục mang Cơn mưa ngang qua để tranh tài trong đêm Liveshow 7."),
)


def recording_credit(text):
    """Use the saved release only for an unambiguous artist assertion."""
    title = r'(?:bai hat |ca khuc |bai )?["“‘«]?con mua ngang qua["”’»]?'
    artist = r'(?:ca si )?(?P<artist>son tung(?: m[ .-]?tp)?|m[ .-]?tp|soobin(?: hoang son)?)'
    words = fold(text).rstrip(".!?")
    for pattern in (title + r" (?:la )?(?:(?:bai hat|ca khuc) )?(?:cua|do) " + artist + r"(?: hat| the hien| trinh bay)?",
                    artist + r" (?:hat|the hien|trinh bay) " + title):
        match = re.fullmatch(pattern, words)
        if match:
            # "X đã hát Y" can be true of a cover, even for a different artist.
            if match["artist"].startswith("soobin"):
                return False if " cua " in words and not words.endswith((" hat", " the hien", " trinh bay")) else None
            return True
    return None


def local_claims(text):
    parts = [p.strip() for p in re.split(r"(?<=[.?!])\s+|[\n;]+", text) if p.strip()]
    if 1 <= len(parts) <= 3 and all(len(p) <= 400 and (
            arithmetic(p) or recording_credit(p) is not None) for p in parts):
        return parts
    return []


def artist_claim(text, title_hint=""):
    """Only simple 'song X by singer Y' assertions, not composer, performance or rights."""
    words = " ".join(text.split()).rstrip(".!?")
    if len(words) > 240 or re.search(
        r"\b(khong|hat lai|cover|remix|sang tac|tac gia|ban quyen|so huu|phien ban|"
        r"cho rang|noi rang|co phai|cua ai|ca si nao|do ai|hay hon|nhac si)\b", fold(words)):
        return None
    match = re.fullmatch(
        r"(?:(bài hát|ca khúc|bài) )?(.{1,130}?) (?:là )?(?:(bài hát|ca khúc|bài) )?của "
        r"(?:ca sĩ )?([\w .'-]{1,70})", words, re.I)
    if not match:
        return None
    title = match[2].strip('“”"‘’ ')
    if not title or (not match[1] and not match[3] and fold(title) != fold(title_hint)):
        return None
    return title, match[4]


def composer_claim(text):
    words = " ".join(text.split()).rstrip(".!?")
    if "tác giả" in words.lower() and not re.search(r"\b(nhạc sĩ|ca khúc|bài hát|bài nhạc)\b", words, re.I):
        return None
    if len(words) > 240 or re.search(
            r"\b(khong|cover|remix|ban quyen|co phai|ai|dong sang tac|hay hon|cho rang|"
            r"tieu thuyet|bai tho|truyen|buc tranh|tac pham van hoc)\b",
            fold(words)):
        return None
    title = r'(?:(?:bài hát|ca khúc|bài) )?(?P<title>.{1,130}?)'
    name = r"(?:(?:nhạc sĩ|ca sĩ) )?(?P<name>[\w .'-]{1,70})"
    work = title + r" (?:là )?(?:(?:ca khúc|bài hát) )?"
    for pattern in (work + r"(?:sáng tác của|của nhạc sĩ|được sáng tác bởi) " + name,
                    work + r"(?:do|được) " + name + r" sáng tác",
                    r"tác giả (?:của )?" + title + r" là " + name,
                    name + r" (?:là tác giả(?: của)?|(?:đã )?sáng tác) " + title):
        match = re.fullmatch(pattern, words, re.I)
        if match:
            return match["title"].strip('“”"‘’ '), match["name"]
    return None


def artist_key(name):
    key = re.sub(r"[^\w]", "", fold(name))
    return {"sontung": "sontungmtp", "mtp": "sontungmtp",
            "soobinhoangson": "soobin"}.get(key, key)


class Release(NamedTuple):
    artist: str
    url: str
    heading: str
    composer: str = ""
    detail: str = ""


def youtube_release(title, url, parsed, heading, snippet):
    """Only use metadata for a specific release. 'Official' in a title alone proves nothing."""
    videos = parse_qs(parsed.query).get("v", [])
    if (parsed.path != "/watch" or len(videos) != 1 or not re.fullmatch(r"[\w-]{11}", videos[0])
            or not isinstance(snippet, str)):
        return None
    text = snippet.replace("\r", "")
    channel = re.search(r"(?im)^- Author: (.+)\n- Verified: yes *$", text)
    if not channel:
        channel = re.search(r"(?im)^## Channel: (.+) \(verified\) *$", text)
    if not channel:
        return None
    owner = re.sub(r" (?:official|[-–] topic)$", "", channel[1], flags=re.I)
    if not re.fullmatch(r"[\w .'-]{1,70}", owner):
        return None
    if heading.casefold() == title.casefold():
        track = re.search(r"(?im)^" + re.escape(title) + r" · ([\w .'-]{1,70})$", text)
        if not track or "Provided to YouTube by " not in text or "Auto-generated by YouTube" not in text:
            return None
        artist = track[1]
        detail = track[0]
    else:
        label = r"official (?:mv|music video|visualizer|audio|lyric video)"
        parts = re.split(r" +[-–|/] +", re.sub(r" +[\[(]" + label + r"[\])]$", "", heading, flags=re.I))
        parts = [part for part in parts if not re.fullmatch(label, part, re.I)]
        if len(parts) != 2 or title.casefold() not in [p.casefold() for p in parts]:
            return None
        artist = parts[1] if parts[0].casefold() == title.casefold() else parts[0]
        detail = channel[0]
    if not re.fullmatch(r"[\w .'-]{1,70}", artist) or artist_key(artist) != artist_key(owner):
        return None
    lines = list(re.finditer(
        r"(?im)^[•* \t-]*(?:sáng tác(?: / composer)?|composer|producer, vocalist, composer lyricist)"
        r"[ \t]*:[ \t]*([\w .'-]{1,70})$", text))
    if len(lines) == 1:
        return Release(artist, url, heading, lines[0][1].strip(), detail + "\n" + lines[0][0])
    return Release(artist, url, heading, detail=detail)


def catalog_match(title, claimed, entries, *, composer=False):
    """Match track or explicitly labelled single metadata, never a general album or playlist."""
    matches = {}
    credits = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("title"), str):
            continue
        url = entry.get("url")
        if not isinstance(url, str) or len(url) > 1900:
            continue
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        if parsed.scheme != "https" or parsed.username or parsed.password:
            continue
        heading = " ".join(entry["title"].strip("\u200e ").split())
        if parsed.netloc in {"www.youtube.com", "youtube.com", "music.youtube.com"}:
            video = youtube_release(title, url, parsed, heading, entry.get("content"))
            if not video:
                continue
            if matches and artist_key(video.artist) != artist_key(next(iter(matches.values())).artist):
                return None
            previous = matches.get("youtube.com")
            if previous and previous.composer:
                if video.composer and artist_key(video.composer) != artist_key(previous.composer):
                    return None
                continue
            matches["youtube.com"] = video
            continue
        if parsed.netloc == "music.apple.com" and "/song/" in parsed.path:
            pattern = r"(.+?) [-–] (?:Song(?: with Lyrics)? by|Bài hát(?: có lời)? của) (.+?) [-–] Apple Music"
        elif parsed.netloc == "music.apple.com" and "/album/" in parsed.path:
            pattern = r"(.+?) [-–] Single [-–] Album by (.+?) [-–] Apple Music"
        elif parsed.netloc == "open.spotify.com" and "/track/" in parsed.path:
            pattern = r"(.+?) [-–] song (?:and lyrics )?by (.+?)(?: \| Spotify)?"
        elif parsed.netloc == "open.spotify.com" and "/album/" in parsed.path:
            pattern = r"(.+?) [-–] Single by (.+?)(?: \| Spotify)?"
        elif parsed.netloc == "hopamviet.vn" and parsed.path.startswith("/chord/song/"):
            pair = re.fullmatch(r"Hợp âm " + re.escape(title) + r" - ([\w .'-]{1,70})", heading, re.I)
            if pair:
                snippet = entry.get("content")
                line = re.search(r"(?im)^[ \t]*Sáng tác:[ \t]*([\w .'-]{1,70})\r?$",
                                 snippet if isinstance(snippet, str) else "")
                if line and (line.start() > 450 or fold(line[1]) in {"various", "chua ro", "khuyet danh"}):
                    line = None
                key = artist_key(pair[1])
                if line and key in credits and credits[key].composer and artist_key(credits[key].composer) != artist_key(line[1]):
                    return None
                if line or key not in credits:
                    credits[key] = Release(pair[1], url, heading, line[1].strip() if line else "",
                                           line[0].strip() if line else "")
            continue
        else:
            continue
        pair = re.fullmatch(pattern, heading, re.I)
        if not pair or title.casefold() != pair[1].casefold():
            continue
        artist = pair[2]
        if (not re.fullmatch(r"[\w .'-]{1,70}", artist)
                or re.search(r"\b(feat|ft|and|with|x)\b", artist, re.I)):
            return None
        if matches and artist_key(artist) != artist_key(next(iter(matches.values())).artist):
            return None
        matches[parsed.netloc] = Release(artist, url, heading)
    if not matches or len(credits) > 1:
        return None
    artist = next(iter(matches.values())).artist
    credit = credits.get(artist_key(artist))
    if len(matches) < 2 and not credit:
        return None
    if credit:
        matches["hopamviet.vn"] = credit
    writers = {artist_key(row.composer) for row in matches.values() if row.composer}
    if len(writers) > 1 or (composer and not writers):
        return None
    actual, supplied = next(iter(writers)) if composer else artist_key(artist), artist_key(claimed)
    if not actual or not supplied or (actual != supplied and (actual in supplied or supplied in actual)):
        return None
    rows = sorted(matches.values(), key=lambda row: "youtube.com/" not in row.url)
    return artist, actual == supplied, rows
