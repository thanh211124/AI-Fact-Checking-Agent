from types import SimpleNamespace

import pytest

from app.agent import verify, Plan
from app.direct import arithmetic, catalog_match, recording_credit
from app.evidence import Claim, FollowUp, vietnam_politics
from app.observability import Run, SavedCheck
from app.ranking import Source, shortlist


def local(text):
    run = Run(mode="live", record=SavedCheck(kind="text", original=text))
    finding, = verify(text, False, SimpleNamespace(run=run)).findings
    assert run.record.findings[0].assessment == finding.assessment
    assert not run.spans
    return finding


@pytest.mark.parametrize("text,expected", [
    ("1+1 = 2", "true"), ("1+ 1  = 3", "false"), ("1+1=-45", "false"),
    ("2 × (3 + 5) = 16", "true"), ("1/3 + 1/3 = 2/3", "true"),
    ("3 - 4 * 2 = -5", "true"), ("0,1 + 0,2 = 0,3", "true"),
    ("1 ÷ 0 = 0", "unverifiable"), ("1 + 1 bằng 4", "false"),
])
def test_exact_math(text, expected):
    f = local(text)
    assert f.verdict == expected and f.calculated and not f.references
    if expected != "unverifiable":
        assert f.confidence == "high" and ("Đúng" if expected == "true" else "Sai") in f.assessment


@pytest.mark.parametrize("text", ["1+1=2 ở đâu", "1+1=2=3", "1 1 = 11", "1+=1", "2**3=8", "1+1=2 kg"])
def test_math_parser_requires_whole_expression(text):
    assert arithmetic(text) is None


@pytest.mark.parametrize("text,expected", [
    ("cơn mưa ngang qua của sơn tùng mtp", "true"),
    ("Bài hát “Cơn Mưa Ngang Qua” là của ca sĩ Sơn Tùng M-TP.", "true"),
    ("Cơn mưa ngang qua của Soobin", "false"),
    ("Cơn mưa ngang qua là của SOOBIN Hoàng Sơn", "false"),
])
def test_credit(text, expected):
    f = local(text)
    assert f.verdict == expected and "Sơn Tùng M-TP" in f.assessment
    assert len(f.references) == 2 and f.references[0].url.host == "music.apple.com"


@pytest.mark.parametrize("text", ["SOOBIN hát lại Cơn mưa ngang qua",
    "Cơn mưa ngang qua do SOOBIN sáng tác", "Cơn mưa ngang qua không phải của SOOBIN",
    "Cơn mưa ngang qua của SOOBIN hay hơn", "SOOBIN hát Cơn Mưa Ngang Qua"])
def test_no_unsupported_credit(text):
    assert recording_credit(text) is None


def catalog_rows():
    return [
        dict(url="https://music.apple.com/vn/song/123", title="Đường về – Song by An – Apple Music"),
        dict(url="https://open.spotify.com/track/456", title="Đường về - song and lyrics by An"),
    ]


@pytest.mark.parametrize("text, verdict", [
    ("Quá đủ rồi là bài hát của coolkid", "true"),
    ("Quá đủ rồi là ca khúc của rhyder", "false"),
    ("Quá Đủ Rồi do RHYDER sáng tác", "false"),
    ("Quá Đủ Rồi là sáng tác của CoolKid", "true"),
    ("Nhạc sĩ CoolKid sáng tác bài hát Quá Đủ Rồi", "true"),
    ("Quá Đủ Rồi là ca khúc do CoolKid sáng tác", "true"),
    ("Quá Đủ Rồi được sáng tác bởi CoolKid", "true"),
    ("Tác giả bài hát Quá Đủ Rồi là RHYDER", "false"),
])
def test_release_and_composer_across_searches(text, verdict):
    meta = dict(title="Hợp âm Quá đủ rồi - CoolKid", url="https://hopamviet.vn/chord/song/test")
    def search(action, **params):
        if params["purpose"] == "event":
            return [meta]
        if params["purpose"] == "original":
            return [dict(title="Quá Đủ Rồi - song and lyrics by CoolKid",
                         url="https://open.spotify.com/track/abc")]
        if params["purpose"] == "counter":
            return [dict(meta, content="Quá đủ rồi\nSáng tác: CoolKid\nNhạc Trẻ")]
        assert "tuoitre.vn" in params["include_domains"]
        return []
    f, = verify(text, False, SimpleNamespace(run=Run(mode="live"), tavily=search)).findings
    assert f.verdict == verdict and "CoolKid sáng tác và thể hiện" in f.assessment
    assert len(f.references) == 2 and "Sáng tác: CoolKid" in f.references[1].quote
    assert any(s.purpose == "background" for s in f.searches)


def test_composition_is_separate_from_artist():
    rows = catalog_rows()
    meta = dict(title="Hợp âm Đường về - An", url="https://hopamviet.vn/chord/song/test")
    assert not catalog_match("Đường về", "An", rows + [meta], composer=True)
    credit = dict(meta, content="Sáng tác: Bình")
    assert catalog_match("Đường về", "Bình", rows + [credit], composer=True)[1]
    assert not catalog_match("Đường về", "An", rows + [credit], composer=True)[1]
    for other in [dict(credit, content="Sáng tác: Hà"), dict(credit, title="Hợp âm Đường về - Nam")]:
        assert not catalog_match("Đường về", "Bình", rows + [credit, other], composer=True)
    for invalid in [dict(credit, url="https://hopamviet.vn.invalid/chord/song/test"),
                    dict(credit, content="Sáng tác: Bình & Nam"), dict(credit, title="Hợp âm Trở về - An")]:
        assert not catalog_match("Đường về", "Bình", rows + [invalid], composer=True)


@pytest.mark.parametrize("artist, verdict", [("An", "true"), ("Bình", "false")])
def test_other_song_metadata(artist, verdict):
    def search(action, **params):
        if params["purpose"] == "original":
            if params["include_domains"] == ["youtube.com"]:
                return []
            assert "music.apple.com" in params["include_domains"]
            return catalog_rows()
        return []
    f, = verify(f"Bài hát Đường về của {artist}", False,
                SimpleNamespace(run=Run(mode="live"), tavily=search)).findings
    assert f.verdict == verdict and "An" in f.assessment and len(f.references) == 2


def video_row():
    return dict(title="An - Đường về (Official MV)", url="https://www.youtube.com/watch?v=abcdefghijk",
                content="- Author: An Official\n- Verified: yes\nComposer: Bình")


@pytest.mark.parametrize("text,expected", [
    ("Đường về là bài hát của An", "true"), ("Đường về là bài hát của Bình", "false"),
    ("Đường về do Bình sáng tác", "true"), ("Đường về do An sáng tác", "false")])
def test_youtube_without_streaming_catalogs(text, expected):
    def search(action, **params):
        if params["purpose"] == "original":
            assert params["include_domains"] == ["youtube.com"]
            return [video_row()]
        if params["purpose"] == "counter":
            return [dict(title="Hợp âm Đường về - An", url="https://hopamviet.vn/chord/song/test")]
        return []
    f, = verify(text, False, SimpleNamespace(run=Run(mode="live"), tavily=search)).findings
    assert f.verdict == expected and "Bình" in f.explanation
    assert f.references[0].url.host == "www.youtube.com"
    assert "Composer: Bình" in f.references[0].quote


def test_youtube_requires_matching_channel_and_release():
    row = video_row()
    for bad in [dict(row, content="Official MV"), dict(row, content="## Channel: Fan (verified)"),
                dict(row, title="An - Đường về (Cover)"), dict(row, title="An - Đường về (OFFICIAL TEASER)"),
                dict(row, url="https://youtube.com.fake/watch?v=abcdefghijk")]:
        assert not catalog_match("Đường về", "An", [bad, catalog_rows()[0]])
    assert not catalog_match("Đường về", "An", [row, row])
    assert not catalog_match("Đường về", "An", [row, catalog_rows()[0],
        dict(title="Hợp âm Đường về - An", url="https://hopamviet.vn/chord/song/test", content="Sáng tác: Hà")])


def test_ambiguous_or_unverified_release_needs_further_review():
    rows = catalog_rows()
    assert not catalog_match("Đường về", "An", rows[:1])
    assert not catalog_match("Đường về", "An", [rows[0], dict(rows[1], title="Đường về - song by Bình")])
    assert not catalog_match("Đường về", "An", [rows[0], dict(rows[1], url="https://open.spotify.com.bad/track/abc")])
    assert not catalog_match("Đường về", "An", [rows[0], dict(rows[1], title="Đường về (Cover) - song by An")])
    single = dict(url="https://music.apple.com/vn/album/123", title="Đường về - Single - Album by An - Apple Music")
    assert catalog_match("Đường về", "An", [single, rows[1]])[1]
    assert not catalog_match("Đường về", "An", [dict(single, title="Đường về - Album by An - Apple Music"), rows[1]])


def test_politics_prefers_official_but_keeps_open_counter_search():
    text = "Quốc hội Việt Nam thông qua luật này."
    assert vietnam_politics(text) and not vietnam_politics("Địa hình Việt Nam có núi.")
    calls = {}
    def search(action, **args):
        calls[args["purpose"]] = args
        return []
    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[Claim(text=text, kind="fact", sensitive=False)])
        assert schema is FollowUp
        return schema(original="Quốc hội", counter="phản biện", critique="ý kiến", response="trả lời")
    verify(text, False, SimpleNamespace(run=Run(mode="live"), tavily=search, generate=generate))
    assert "quochoi.vn" in calls["original"]["include_domains"]
    assert "include_domains" not in calls["counter"]
    pool = {h:Source(title=h, url="https://"+h, purpose="event", priority=i, content=h)
            for h,i in [("quochoi.vn.example.org",98),("news.example",99),("mofa.gov.vn",80)]}
    choices, _ = shortlist(pool, 2, prefer_government=True)
    assert [s.url.host for s in choices] == ["mofa.gov.vn", "news.example"]
    assert choices[0].priority == 80
