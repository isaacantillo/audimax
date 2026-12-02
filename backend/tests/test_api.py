import subprocess
import uuid

import pytest

from app import storage
from app.db import SessionLocal
from app.jobs import pipeline as p
from app.jobs import tasks
from app.models import Lecture
from tests.conftest import make_audio


@pytest.fixture
def deferred(monkeypatch):
    """The API enqueues jobs; tests run the stages themselves, so just record what was enqueued."""
    calls: list[tuple[str, dict]] = []

    async def fake_defer(task, lecture_id, **kw):
        calls.append((task.name, {"lecture_id": lecture_id, **kw}))

    monkeypatch.setattr(tasks, "defer", fake_defer)
    return calls


async def run_original(lecture_id):
    await p.run_transcribe(lecture_id)
    await p.run_translate(lecture_id)
    await p.run_summary(lecture_id)


async def test_everything_requires_login(client):
    for path in ("/api/courses", "/api/jobs", "/api/search?q=hello", "/api/media/lectures/x"):
        assert (await client.get(path)).status_code == 401
    assert (await client.get("/api/health")).status_code == 200


async def test_login_rejects_bad_credentials(client):
    assert (await client.post("/api/auth/login", json={"username": "tester", "password": "nope"})).status_code == 401
    assert (await client.post("/api/auth/login", json={"username": "ghost", "password": "x"})).status_code == 401


async def test_upload_process_and_read_a_lecture(authed, tmp_path, deferred):
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    assert course["lecture_count"] == 0

    files = [("files", (f"SE1_L1_{n}.mp3", make_audio(tmp_path / f"a{n}.mp3", s).read_bytes(), "audio/mpeg")) for n, s in ((2, 30), (1, 40))]
    r = await authed.post("/api/lectures", data={"course_id": course["id"]}, files=files)
    assert r.status_code == 201, r.text
    lecture = r.json()
    assert lecture["title"] == "SE1_L1"  # derived from the file names, part suffix dropped
    assert deferred == [("transcribe_lecture", {"lecture_id": lecture["id"]})]

    detail = (await authed.get(f"/api/lectures/{lecture['id']}")).json()
    assert detail["status"] == "uploaded"
    assert [x["filename"] for x in detail["parts"]] == ["SE1_L1_2.mp3", "SE1_L1_1.mp3"], "parts keep the order they were sent in"


    lid = uuid.UUID(lecture["id"])
    await run_original(lid)

    detail = (await authed.get(f"/api/lectures/{lecture['id']}")).json()
    assert detail["status"] == "ready" and len(detail["transcript_segments"]) > 10
    assert detail["transcript_segments"][0]["text_translated"].startswith("[EN]")
    assert detail["parts"][1]["offset"] == pytest.approx(detail["parts"][0]["duration"], abs=0.01)
    assert "english" not in detail

    lectures = (await authed.get(f"/api/courses/{course['id']}/lectures")).json()
    assert "Stub summary" in lectures[0]["summary"] and "has_english" not in lectures[0]
    assert (await authed.get("/api/courses")).json()[0]["has_active_jobs"] is False
    for path in (f"/api/lectures/{lecture['id']}/english", f"/api/lectures/{lecture['id']}/english/chunks/0/rerun"):
        assert (await authed.post(path)).status_code in (404, 405), "the English version is gone"


async def test_upload_validation(authed, deferred):
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    r = await authed.post("/api/lectures", data={"course_id": course["id"]}, files=[("files", ("notes.txt", b"hi", "text/plain"))])
    assert r.status_code == 422
    r = await authed.post("/api/lectures", data={"course_id": "00000000-0000-0000-0000-000000000000"}, files=[("files", ("a.mp3", b"x", "audio/mpeg"))])
    assert r.status_code == 404
    assert deferred == []


async def test_qta_voice_memo_is_stored_as_m4a(authed, tmp_path, deferred):
    """Like a spatial Voice Memo: the first track is in a codec ffmpeg doesn't know, the second is AAC."""
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    mov = tmp_path / "memo.mov"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=30", "-map", "0:a", "-map", "0:a",
         "-c:a:0", "alac", "-c:a:1", "aac", str(mov)],
        check=True,
    )
    memo = mov.read_bytes().replace(b"alac", b"apac")
    r = await authed.post("/api/lectures", data={"course_id": course["id"]}, files=[("files", ("New Recording.QTA", memo, "application/octet-stream"))])
    assert r.status_code == 201, r.text
    lecture_id = r.json()["id"]
    key = f"lectures/{lecture_id}/parts/0-New_Recording.m4a"
    codecs = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(storage.local_path(key))],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert codecs == ["aac"]

    await run_original(uuid.UUID(lecture_id))
    detail = (await authed.get(f"/api/lectures/{lecture_id}")).json()
    assert detail["status"] == "ready" and detail["parts"][0]["filename"] == "New_Recording.m4a"
    assert detail["duration_seconds"] == pytest.approx(30, abs=1)


async def test_broken_qta_is_rejected(authed, deferred):
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    r = await authed.post("/api/lectures", data={"course_id": course["id"]}, files=[("files", ("a.qta", b"not audio", "audio/quicktime"))])
    assert r.status_code == 422 and "a.qta" in r.json()["detail"]
    assert deferred == [] and (await authed.get(f"/api/courses/{course['id']}/lectures")).json() == []


async def test_search_finds_words_in_transcripts_and_translations(authed, lecture_id):
    await run_original(lecture_id)
    async with SessionLocal() as db:
        course_id = str((await db.get(Lecture, lecture_id)).course_id)  # type: ignore[union-attr]

    r = (await authed.get("/api/search", params={"q": "softwareentwicklung"})).json()  # case-insensitive
    german = r["hits"]
    assert "kind" not in german[0] and "paragraph_id" not in german[0]
    assert german and all("oftwareentwicklung" in (h["text"] + (h["text_translated"] or "")) for h in german)
    assert all(h["lecture_id"] == str(lecture_id) and h["lecture_title"] == "SE1 L1" for h in r["hits"])
    # Hits come in timeline order, so results read like the lecture.
    starts = [h["start"] for h in german]
    assert starts == sorted(starts)

    # A part of a word matches too ("Vererbung" inside "Mehrfachvererbung").
    assert (await authed.get("/api/search", params={"q": "entwicklung"})).json()["hits"]

    # Filtering by course; another course has nothing.
    assert (await authed.get("/api/search", params={"q": "Wort", "course_id": course_id})).json()["hits"]
    other = (await authed.post("/api/courses", json={"name": "Other"})).json()
    assert (await authed.get("/api/search", params={"q": "Wort", "course_id": other["id"]})).json()["hits"] == []

    # Wildcards are matched literally, not as "everything".
    assert (await authed.get("/api/search", params={"q": "%%"})).json()["hits"] == []
    assert (await authed.get("/api/search", params={"q": "W_rt"})).json()["hits"] == []

    # Limits are reported, not silent.
    small = (await authed.get("/api/search", params={"q": "Wort", "limit": 3})).json()
    assert small["truncated"] is True and len(small["hits"]) == 3

    assert (await authed.get("/api/search", params={"q": "x"})).status_code == 422, "one letter would match everything"
    assert (await authed.get("/api/search", params={"q": "zzzzqqq"})).json() == {"query": "zzzzqqq", "hits": [], "truncated": False}


async def test_jobs_list_and_retry_only_failed(authed):
    assert (await authed.get("/api/jobs")).json() == []
    assert (await authed.post("/api/jobs/999/retry")).status_code == 404


async def test_deleting_a_lecture_removes_its_files_and_data(authed, lecture_id):
    from app import storage

    key = f"lectures/{lecture_id}/parts/0-SE1_L1_1.mp3"
    assert storage.exists(key)
    assert (await authed.delete(f"/api/lectures/{lecture_id}")).status_code == 204
    assert not storage.exists(key)
    assert (await authed.get(f"/api/lectures/{lecture_id}")).status_code == 404
    assert (await authed.get("/api/search", params={"q": "Wort"})).json()["hits"] == []


async def test_login_is_rate_limited_after_repeated_failures(client):
    from app.routers.auth import login_failures

    for key in list(login_failures._failures):
        login_failures.reset(key)
    bad = {"username": "tester", "password": "wrong"}
    codes = [(await client.post("/api/auth/login", json=bad)).status_code for _ in range(login_failures.max_failures)]
    assert set(codes) == {401}
    blocked = await client.post("/api/auth/login", json={"username": "tester", "password": "correct horse"})
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0, "even the right password is refused while blocked"
    for key in list(login_failures._failures):
        login_failures.reset(key)
    assert (await client.post("/api/auth/login", json={"username": "tester", "password": "correct horse"})).status_code == 200


def test_failure_limiter_forgets_old_failures(monkeypatch):
    from app import ratelimit
    from app.ratelimit import FailureLimiter

    now = [1000.0]
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: now[0])
    limiter = FailureLimiter(max_failures=2, window=60)
    limiter.fail("a"), limiter.fail("a")
    assert limiter.blocked("a") and not limiter.blocked("b")
    now[0] += 61
    assert not limiter.blocked("a")


async def test_transcript_download_in_each_version(authed, lecture_id):
    url = f"/api/lectures/{lecture_id}/transcript.txt"
    assert (await authed.get(url)).status_code == 409, "nothing to download before the transcript exists"
    await run_original(lecture_id)

    german = await authed.get(url, params={"version": "original"})
    assert german.status_code == 200 and german.headers["content-type"] == "text/plain; charset=utf-8"
    assert 'attachment; filename="SE1 L1 - original.txt"' in german.headers["content-disposition"]
    body = german.text.splitlines()
    assert body[0] == "SE1 L1" and body[1].startswith("German original · 1:10")
    assert "Recordings: SE1_L1_1.mp3 from 0:00, SE1_L1_2.mp3 from 0:40" in german.text, "the header says where each file starts"
    sentences = [l for l in body if l.startswith("[")]
    detail = (await authed.get(f"/api/lectures/{lecture_id}")).json()["transcript_segments"]
    assert len(sentences) == len(detail) and sentences[0].startswith("[0:00] ")
    assert "[EN]" not in german.text

    english = (await authed.get(url, params={"version": "translation"})).text
    assert english.splitlines()[1].startswith("English translation")
    assert f"[0:00] {detail[0]['text_translated']}" in english
    assert f"[0:00] {detail[0]['text_original']}" not in english, "the translation file has no untranslated lines"

    both = (await authed.get(url, params={"version": "both"})).text
    lines = both.split("\n")
    first = next(i for i, l in enumerate(lines) if l.startswith("[0:00]"))
    assert lines[first].endswith(detail[0]["text_original"])
    assert lines[first + 1].strip() == detail[0]["text_translated"] and lines[first + 1].startswith("      "), "translation sits under its sentence"
    assert lines[first + 2] == "", "a blank line between sentence pairs"

    plain = (await authed.get(url, params={"version": "original", "timestamps": "false"})).text
    assert "[0:00]" not in plain and detail[0]["text_original"] in plain

    assert (await authed.get(url, params={"version": "klingon"})).status_code == 422
    assert (await authed.get(url)).text == german.text, "the default is the German original"


async def test_transcript_download_handles_accents_and_hour_long_clocks(authed, lecture_id):
    from app.services.export import clock

    assert [clock(s) for s in (0, 59, 61, 3599, 3600, 3725)] == ["0:00", "0:59", "1:01", "59:59", "1:00:00", "1:02:05"]
    await run_original(lecture_id)
    async with SessionLocal() as db:
        lecture = await db.get(Lecture, lecture_id)
        lecture.title = "Softwaretechnik Übung/Teil 1"  # type: ignore[union-attr]
        await db.commit()
    r = await authed.get(f"/api/lectures/{lecture_id}/transcript.txt", params={"version": "both"})
    disposition = r.headers["content-disposition"]
    assert 'filename="Softwaretechnik _bung_Teil 1 - both.txt"' in disposition, "ASCII fallback has no path separators"
    assert "filename*=UTF-8''Softwaretechnik%20%C3%9Cbung%2FTeil%201%20-%20both.txt" in disposition
    assert r.text.startswith("Softwaretechnik Übung/Teil 1\n")


async def test_transcript_download_requires_login(client, lecture_id):
    assert (await client.get(f"/api/lectures/{lecture_id}/transcript.txt")).status_code == 401


async def test_import_from_a_link_downloads_then_runs_the_normal_pipeline(authed, deferred, tmp_path, monkeypatch):
    from app.services import stream

    monkeypatch.setattr(stream, "check_link", lambda url: url)
    fetched = []

    def fake_download(url, dest):
        fetched.append(url)
        make_audio(tmp_path / "s.mp3", 30)
        dest.write_bytes((tmp_path / "s.mp3").read_bytes())

    monkeypatch.setattr(stream, "download_audio", fake_download)
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    url = "https://vod-01.example.org/u_stream/smil:x_presentation.smil/playlist.m3u8"
    r = await authed.post("/api/lectures/import", data={"course_id": course["id"], "url": url, "title": "VO 3"})
    assert r.status_code == 201, r.text
    lecture = r.json()
    assert lecture["title"] == "VO 3"
    assert deferred == [("import_lecture", {"lecture_id": lecture["id"], "url": url})]
    assert (await authed.get(f"/api/lectures/{lecture['id']}")).json()["status"] == "downloading"

    lid = uuid.UUID(lecture["id"])
    await p.run_import(lid, url)
    await p.run_import(lid, url)  # a retry doesn't download again
    assert fetched == [url]
    assert (await authed.get(f"/api/lectures/{lecture['id']}")).json()["status"] == "uploaded"
    await run_original(lid)
    detail = (await authed.get(f"/api/lectures/{lecture['id']}")).json()
    assert detail["status"] == "ready" and detail["parts"][0]["filename"] == "recording.m4a"


async def test_import_rejects_bad_links(authed, deferred):
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    for url in ("file:///etc/passwd", "not a link", "http://127.0.0.1:8000/x.m3u8", "http://localhost/x.m3u8", "http://10.0.0.5/x.m3u8"):
        r = await authed.post("/api/lectures/import", data={"course_id": course["id"], "url": url})
        assert r.status_code == 422, url
    assert deferred == []


async def test_a_failed_download_marks_the_lecture_failed(authed, deferred, monkeypatch):
    from app.services import stream

    monkeypatch.setattr(stream, "check_link", lambda url: url)

    def boom(url, dest):
        raise RuntimeError("could not download the stream: 404 Not Found")

    monkeypatch.setattr(stream, "download_audio", boom)
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    lecture = (await authed.post("/api/lectures/import", data={"course_id": course["id"], "url": "https://x.org/a.m3u8"})).json()
    with pytest.raises(RuntimeError):
        await p.run_import(uuid.UUID(lecture["id"]), "https://x.org/a.m3u8")
    detail = (await authed.get(f"/api/lectures/{lecture['id']}")).json()
    assert detail["status"] == "failed" and "404" in detail["error"]


def test_language_detection():
    from app.services.language import detect

    de = "Also, wir haben jetzt die Klasse, und die ist nicht abstrakt, das ist hier wichtig. " * 5
    en = "So we have the class here, and it is not abstract, that is what matters for the exam. " * 5
    assert detect(de) == "de" and detect(en) == "en"
    assert detect("Softwareentwicklung Wort", "english") == "en", "too few common words: the provider decides"
    assert detect("", None) == "de"


async def test_english_lecture_is_not_translated_and_gets_a_title(authed, tmp_path, deferred, monkeypatch):
    from app.services import stub

    german = stub.transcript

    def english(path):
        data = german(path)
        sentence = "so we have the class and this is what it does for the exam".split()
        for i, w in enumerate(data["words"]):
            w["word"] = sentence[i % len(sentence)] + ("." if w["word"].endswith(".") else "")
        data["language"] = "english"
        return data

    monkeypatch.setattr(stub, "transcript", english)
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    files = [("files", ("talk.mp3", make_audio(tmp_path / "a.mp3", 40).read_bytes(), "audio/mpeg"))]
    lecture = (await authed.post("/api/lectures", data={"course_id": course["id"]}, files=files)).json()
    assert lecture["title"] == "talk"  # placeholder until the content is known
    await run_original(uuid.UUID(lecture["id"]))

    detail = (await authed.get(f"/api/lectures/{lecture['id']}")).json()
    assert detail["status"] == "ready" and detail["language"] == "en"
    assert detail["title"] == "Stub Lecture Title"
    assert all(s["text_translated"] is None for s in detail["transcript_segments"])
    base = f"/api/lectures/{lecture['id']}/transcript.txt"
    r = await authed.get(base, params={"version": "original"})
    assert r.status_code == 200 and "English original" in r.text and "[EN]" not in r.text
    assert (await authed.get(base, params={"version": "translation"})).status_code == 409
    assert (await authed.get(f"/api/courses/{course['id']}/lectures")).json()[0]["language"] == "en"


async def test_a_given_title_is_kept_and_lectures_list_newest_first(authed, tmp_path, deferred):
    course = (await authed.post("/api/courses", json={"name": "SE1"})).json()
    ids = []
    for name in ("first", "second"):
        files = [("files", ("a.mp3", make_audio(tmp_path / "a.mp3", 30).read_bytes(), "audio/mpeg"))]
        ids.append((await authed.post("/api/lectures", data={"course_id": course["id"], "title": name}, files=files)).json()["id"])
    await run_original(uuid.UUID(ids[0]))
    detail = (await authed.get(f"/api/lectures/{ids[0]}")).json()
    assert detail["title"] == "first" and detail["language"] == "de"
    assert [l["title"] for l in (await authed.get(f"/api/courses/{course['id']}/lectures")).json()] == ["second", "first"]


async def test_migration_0008_fixes_english_lectures_marked_german(authed, tmp_path, deferred, monkeypatch, lecture_id):
    import asyncio

    from alembic.config import Config
    from sqlalchemy import update

    from alembic import command
    from app.models import Unit
    from app.services import stub

    german_transcript = stub.transcript
    await run_original(lecture_id)  # a German lecture: must keep its translation

    def english(path):
        data = german_transcript(path)
        sentence = "so we have the class and this is what it does for the exam".split()
        for i, w in enumerate(data["words"]):
            w["word"] = sentence[i % len(sentence)] + ("." if w["word"].endswith(".") else "")
        data["language"] = "english"
        return data

    monkeypatch.setattr(stub, "transcript", english)
    course = (await authed.post("/api/courses", json={"name": "Vis"})).json()
    files = [("files", ("vis.mp3", make_audio(tmp_path / "v.mp3", 40).read_bytes(), "audio/mpeg"))]
    eng = uuid.UUID((await authed.post("/api/lectures", data={"course_id": course["id"]}, files=files)).json()["id"])
    await run_original(eng)
    async with SessionLocal() as db:  # the state 0005 left behind: German, with English-to-English "translations"
        await db.execute(update(Lecture).where(Lecture.id == eng).values(language="de"))
        await db.execute(update(Unit).where(Unit.lecture_id == eng).values(text_en="[EN] same"))
        await db.commit()

    cfg = Config("alembic.ini")
    await asyncio.to_thread(command.downgrade, cfg, "0007")
    await asyncio.to_thread(command.upgrade, cfg, "head")

    english_detail = (await authed.get(f"/api/lectures/{eng}")).json()
    assert english_detail["language"] == "en"
    assert all(s["text_translated"] is None for s in english_detail["transcript_segments"])
    german_detail = (await authed.get(f"/api/lectures/{lecture_id}")).json()
    assert german_detail["language"] == "de" and german_detail["transcript_segments"][0]["text_translated"].startswith("[EN]")


def _probe_with(monkeypatch, handler):
    import httpx

    from app.services import stream

    monkeypatch.setattr(stream, "check_url", lambda url: url)
    monkeypatch.setattr(stream, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False))
    return stream


def test_probe_rejects_a_moodle_page_that_redirects_to_a_login(monkeypatch):
    import httpx

    def handler(request):
        if request.url.host == "moodle.univie.ac.at":
            return httpx.Response(303, headers={"location": "https://weblogin.univie.ac.at/idp/profile/SAML2/Redirect/SSO?x=1"})
        return httpx.Response(200, headers={"content-type": "text/html;charset=utf-8"}, text="<!DOCTYPE html><html>login</html>")

    stream = _probe_with(monkeypatch, handler)
    with pytest.raises(stream.BadLink, match="web page \\(it asks for a login\\), not a video stream"):
        stream.probe("https://moodle.univie.ac.at/mod/streamlti/view.php?id=20067688")


def test_probe_accepts_playlists_and_media_and_names_other_failures(monkeypatch):
    import httpx

    responses = {
        "/playlist.m3u8": httpx.Response(200, headers={"content-type": "application/vnd.apple.mpegurl"}, text="#EXTM3U\n#EXT-X-VERSION:3\n"),
        "/odd-type.m3u8": httpx.Response(200, headers={"content-type": "text/plain"}, text="  #EXTM3U\n"),
        "/talk.mp4": httpx.Response(200, headers={"content-type": "video/mp4"}, content=b"\x00\x00\x00\x18ftypmp42"),
        "/private": httpx.Response(403),
        "/gone": httpx.Response(404),
        "/page": httpx.Response(200, headers={"content-type": "application/octet-stream"}, text="<html><body>hi</body></html>"),
        "/loop": httpx.Response(302, headers={"location": "/loop"}),
    }
    stream = _probe_with(monkeypatch, lambda request: responses[request.url.path])
    for ok in ("/playlist.m3u8", "/odd-type.m3u8", "/talk.mp4"):
        stream.probe("https://vod.example.org" + ok)
    for path, message in (("/private", "needs a login"), ("/gone", "404"), ("/page", "web page, not a video stream"), ("/loop", "too many")):
        with pytest.raises(stream.BadLink, match=message):
            stream.probe("https://vod.example.org" + path)


def test_redirects_into_a_private_network_are_refused(monkeypatch):
    import httpx

    from app.services import stream

    monkeypatch.setattr(stream, "_client", lambda: httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "http://127.0.0.1:8000/x.m3u8"})),
        follow_redirects=False,
    ))
    monkeypatch.setattr(stream.socket, "getaddrinfo", lambda host, port: [(None, None, None, None, (host if host[0].isdigit() else "93.184.215.14", port))])
    with pytest.raises(stream.BadLink, match="private network"):
        stream.check_link("https://cdn.example.org/playlist.m3u8")
