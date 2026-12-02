import pytest

from app.services import llm
from app.services import transcription as tr


async def test_llm_translation_keeps_sentence_order_across_batches(monkeypatch):
    async def fake_ask(system, user, schema, **_):
        import json

        items = json.loads(user)
        return schema(sentences=[{"id": s["id"], "en": f"EN:{s['de']}"} for s in reversed(items)])

    monkeypatch.setattr(llm, "ask", fake_ask)
    texts = [f"Satz {i}." for i in range(tr.LLM_BATCH * 2 + 5)]
    assert await tr.translate_llm(texts) == [f"EN:{t}" for t in texts]


async def test_llm_translation_retries_once_then_fails_on_missing_ids(monkeypatch):
    calls = 0

    async def fake_ask(system, user, schema, **_):
        nonlocal calls
        calls += 1
        return schema(sentences=[{"id": 0, "en": "only one"}])

    monkeypatch.setattr(llm, "ask", fake_ask)
    with pytest.raises(ValueError, match="alignment"):
        await tr.translate_llm(["Eins.", "Zwei."])
    assert calls == 2


def test_provider_error_body_raises_instead_of_being_stored_as_transcript():
    error_body = {"text": None, "words": None, "segments": None, "error": {"code": 524, "message": "Provider returned 524"}}
    with pytest.raises(RuntimeError, match="Provider returned 524"):
        tr.check_transcript(error_body)
    tr.check_transcript({"text": "Hallo.", "words": [], "segments": [], "error": None})


def test_chunk_transcripts_are_merged_onto_one_timeline():
    a = {"language": "german", "duration": 600.0, "text": "Hallo.", "words": [{"word": "Hallo.", "start": 1.0, "end": 1.5}],
         "segments": [{"text": "Hallo.", "start": 1.0, "end": 1.5}]}
    b = {"language": "german", "duration": 30.0, "text": "Tschüss.", "words": [{"word": "Tschüss.", "start": 2.0, "end": 2.5}],
         "segments": [{"text": "Tschüss.", "start": 2.0, "end": 2.5}]}
    merged = tr.merge_transcripts([(0.0, a), (600.0, b)])
    assert merged["duration"] == 630.0
    assert merged["text"] == "Hallo. Tschüss."
    assert [w["start"] for w in merged["words"]] == [1.0, 602.0]
    assert [s["end"] for s in merged["segments"]] == [1.5, 602.5]
    assert [u.text for u in tr.build_units([{"offset": 0.0, "transcript": merged}])] == ["Hallo.", "Tschüss."]
