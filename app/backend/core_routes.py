"""The app's routes that need no AI model (no Ollama, Whisper or TTS): settings, saved page state, progress,
lessons and their reviews, the dictionary lookup, the vocabulary notebook, word study, patterns, self-tests.

The computer's app (main.py) includes this router; the phone app (mobile/) runs the same router in the browser
(Pyodide), so both compute everything with the same code. Keep AI-dependent routes in main.py.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from . import dictionary, errors, lessons, patterns, progress, reviews, selftest, ui_state, vocab, words
from .settings_store import get_settings, update_settings

router = APIRouter()
settings_hooks = []  # callables (previous, settings) run after the settings changed


@router.get("/api/settings")
def read_settings():
    return get_settings()


@router.put("/api/settings")
async def write_settings(changes: dict[str, str | int | float]):
    previous = get_settings()
    if "level" in changes:
        changes = {**changes, "level_confirmed": "1"}
    settings = update_settings(changes)
    for hook in settings_hooks:  # main.py: load another chat / speech model when that setting changed
        hook(previous, settings)
    return settings


@router.get("/api/state/{key}")
def state_get(key: str):
    """Saved work in progress (null when there is none)."""
    if not ui_state.valid_key(key):
        raise HTTPException(400, "Geçersiz anahtar.")
    return {"value": ui_state.get(key)}


@router.put("/api/state/{key}")
async def state_put(key: str, request: Request):
    if not ui_state.valid_key(key):
        raise HTTPException(400, "Geçersiz anahtar.")
    try:
        ui_state.put(key, (await request.json()).get("value"))
    except ValueError as e:
        raise HTTPException(413, str(e))
    return {"ok": True}


@router.delete("/api/state/{key}")
def state_delete(key: str):
    if not ui_state.valid_key(key):
        raise HTTPException(400, "Geçersiz anahtar.")
    ui_state.delete(key)
    return {"ok": True}


@router.get("/api/stats")
def stats(days: int = Query(default=30, ge=7, le=365)):
    return progress.overview(days)


@router.get("/api/weak-points")
def weak_points(days: int = Query(default=30, ge=7, le=365)):
    items = progress.weak_points(days)
    for w in items:
        w["lessons"] = lessons.for_category(w["category"])  # "📘 İlgili ders"
    return items


@router.get("/api/lessons")
def lessons_overview():
    """All lessons with progress, per-level counts and recommendations; the reviews due (backend/reviews.py)."""
    return lessons.overview() | {"reviews": reviews.overview()}


@router.get("/api/lessons/{lesson_id}")
def lesson_detail(lesson_id: str):
    lesson = lessons.open_lesson(lesson_id)
    if lesson is None:
        raise HTTPException(404, "Ders bulunamadı.")
    return lesson | {"review_card": reviews.card(lessons.BY_ID[lesson_id])}  # 📌 Özet


@router.get("/api/reviews")
def reviews_overview():
    """Finished lessons due for review today (spaced repetition), the next ones and the weak topics."""
    return reviews.overview()


@router.get("/api/reviews/count")
def reviews_count():
    return {"due": reviews.due_count()}  # the number next to 📘 Dersler in the menu


@router.get("/api/reviews/{lesson_id}")
def review_start(lesson_id: str):
    """A review: the lesson's summary card and a short quiz of its own exercises."""
    r = reviews.start(lesson_id)
    if r is None:
        raise HTTPException(404, "Ders bulunamadı.")
    return r


class ReviewResult(BaseModel):
    items: list[int] = Field(min_length=1, max_length=50)
    wrong: list[int] = Field(default_factory=list, max_length=50)


@router.post("/api/reviews/{lesson_id}")
def review_record(lesson_id: str, body: ReviewResult):
    try:
        return reviews.record(lesson_id, body.items, body.wrong)
    except ValueError as e:
        raise HTTPException(400, str(e))


class LessonResult(BaseModel):
    correct: int = Field(ge=0)
    total: int = Field(ge=1)


@router.delete("/api/lessons/{lesson_id}/progress")
def lesson_reset(lesson_id: str):
    lessons.reset(lesson_id)
    return {"ok": True}


@router.post("/api/lessons/{lesson_id}/result")
def lesson_result(lesson_id: str, body: LessonResult):
    if lesson_id not in lessons.BY_ID:
        raise HTTPException(404, "Ders bulunamadı.")
    return lessons.save_result(lesson_id, min(body.correct, body.total), body.total)


@router.get("/api/dictionary/lookup")
def dictionary_lookup(word: str):
    result = dictionary.lookup(word)
    result["available"] = dictionary.available()
    result["in_vocab"] = bool(vocab.contains([result["lemma"], result["query"]]))
    return result


class VocabRequest(BaseModel):
    word: str = Field(min_length=1, max_length=120)
    meaning_tr: str = Field(default="", max_length=300)
    definition: str = Field(default="", max_length=500)
    example: str = Field(default="", max_length=500)
    context: str = Field(default="", max_length=600)
    ipa: str = Field(default="", max_length=80)
    source: str = Field(default="manual", max_length=20)
    session_id: int | None = None


@router.get("/api/vocab")
def vocab_list(q: str = ""):
    return vocab.list_all(q)


@router.post("/api/vocab")
def vocab_add(body: VocabRequest):
    entry, created = vocab.add(**body.model_dump())
    return {**entry, "created": created}


class VocabUpdate(BaseModel):
    meaning_tr: str | None = None
    definition: str | None = None
    example: str | None = None


@router.patch("/api/vocab/{vocab_id}")
def vocab_update(vocab_id: int, body: VocabUpdate):
    entry = vocab.update(vocab_id, body.model_dump(exclude_none=True))
    if entry is None:
        raise HTTPException(404, "Kelime bulunamadı.")
    return entry


@router.delete("/api/vocab/{vocab_id}")
def vocab_delete(vocab_id: int):
    vocab.delete(vocab_id)
    return {"ok": True}


@router.get("/api/vocab/due")
def vocab_due(limit: int = Query(50, ge=1, le=10000)):
    return vocab.due(limit)


@router.get("/api/vocab/stats")
def vocab_stats():
    return {**vocab.stats(), "dictionary": dictionary.available()}


class ReviewRequest(BaseModel):
    grade: Literal["again", "hard", "good"]


@router.post("/api/vocab/{vocab_id}/review")
def vocab_review(vocab_id: int, body: ReviewRequest):
    entry = vocab.review(vocab_id, body.grade)
    if entry is None:
        raise HTTPException(404, "Kelime bulunamadı.")
    return entry


@router.get("/api/words")
def words_overview():
    return words.overview()


@router.get("/api/words/level/{level}")
def words_level(level: str):
    if level not in words.LISTS:
        raise HTTPException(404, "Seviye bulunamadı.")
    return {"level": level, "words": words.level_words(level)}


class LearnRequest(BaseModel):
    words: list[str] = Field(min_length=1, max_length=50)


@router.post("/api/words/learn")
def words_learn(body: LearnRequest):
    return words.learn(body.words)


@router.get("/api/words/examples")
def words_examples(word: str):
    return {"examples": words.examples(word)}


@router.delete("/api/words/examples/{example_id}")
def words_delete_example(example_id: int):
    words.delete_example(example_id)
    return {"ok": True}


@router.get("/api/patterns")
def patterns_overview():
    return patterns.overview()


@router.get("/api/patterns/level/{level}")
def patterns_level(level: str):
    if level not in patterns.LEVELS:
        raise HTTPException(404, "Seviye bulunamadı.")
    return {"level": level, "patterns": patterns.level_patterns(level)}


@router.get("/api/patterns/due")
def patterns_due(limit: int = Query(50, ge=1, le=10000)):
    return patterns.due(limit)


class PatternIds(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=50)


@router.post("/api/patterns/learn")
def patterns_learn(body: PatternIds):
    return patterns.learn(body.ids)


@router.post("/api/patterns/{pattern_id}/review")
def patterns_review(pattern_id: str, body: ReviewRequest):
    entry = patterns.review(pattern_id, body.grade)
    if entry is None:
        raise HTTPException(404, "Kalıp öğrenme listende değil.")
    return entry


@router.delete("/api/patterns/{pattern_id}/progress")
def patterns_forget(pattern_id: str):
    return {"ok": patterns.forget(pattern_id)}


@router.get("/api/selftest")
def selftest_overview():
    return selftest.overview()


class SelftestStart(BaseModel):
    kind: Literal["type", "mini"]
    qtype: str | None = None
    count: int | None = Field(default=None, ge=1, le=80)
    timing: Literal["standard", "relaxed", "none"] = "standard"


@router.post("/api/selftest/start")
def selftest_start(body: SelftestStart):
    try:
        return selftest.start(body.kind, body.qtype, body.count, body.timing)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/selftest/attempts/{attempt_id}")
def selftest_attempt(attempt_id: int):
    a = selftest.get_attempt(attempt_id)
    if a is None:
        raise HTTPException(404, "Süren test bulunamadı.")
    return a


class SelftestAnswers(BaseModel):
    answers: dict[str, int] = Field(default_factory=dict)


@router.put("/api/selftest/attempts/{attempt_id}/answers")
def selftest_save(attempt_id: int, body: SelftestAnswers):
    if not selftest.save_answers(attempt_id, body.answers):
        raise HTTPException(404, "Süren test bulunamadı.")
    return {"ok": True}


@router.post("/api/selftest/attempts/{attempt_id}/finish")
def selftest_finish(attempt_id: int, body: SelftestAnswers):
    r = selftest.finish(attempt_id, body.answers)
    if r is None:
        raise HTTPException(404, "Süren test bulunamadı.")
    return r


@router.get("/api/selftest/attempts/{attempt_id}/result")
def selftest_result(attempt_id: int):
    r = selftest.get_result(attempt_id)
    if r is None:
        raise HTTPException(404, "Sonuç bulunamadı.")
    return r


@router.delete("/api/selftest/attempts/{attempt_id}")
def selftest_delete(attempt_id: int):
    selftest.delete_attempt(attempt_id)
    return {"ok": True}


@router.get("/api/error-categories")
def error_categories():
    """The fixed error taxonomy (stable ids + labels) — the only source the UI uses."""
    return {"version": errors.TAXONOMY_VERSION,
            "categories": [{k: c[k] for k in ("id", "name", "tr")} for c in errors.CATEGORIES]}
