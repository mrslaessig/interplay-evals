"""Code-based graders. Each returns (passed: bool, detail: str).

They check the hard contract the app relies on. Softer qualities (relevance, tone) go to
the LLM judge in judge.py.
"""

import re

from .schema import Suggestion

GERMAN_MARKERS = {"und", "nicht", "deine", "dein", "du", "euch", "ihr", "wie", "was", "eine", "einen", "für", "mit", "diese", "woche"}
ENGLISH_MARKERS = {"and", "the", "your", "you", "what", "how", "this", "week", "with", "for", "one", "each"}


def client_facing_text(s: Suggestion) -> str:
    """Everything the client will read in the email (the reason line stays with the coach)."""
    return " ".join([s.title, s.intro, *s.questions, *(p.title for p in s.picks)])


def detect_language(text: str) -> str:
    words = re.findall(r"[a-zäöüß]+", text.lower())
    de = sum(w in GERMAN_MARKERS for w in words)
    en = sum(w in ENGLISH_MARKERS for w in words)
    return "de" if de > en else "en"


def g_question_count(case: dict, s: Suggestion) -> tuple[bool, str]:
    n = len(s.questions)
    # The prompt asks for 2-4 questions to fill gaps; 0-1 is fine when program picks carry the week.
    ok = n <= 4 and (n >= 2 or len(s.picks) >= 1)
    return ok, f"{n} questions, {len(s.picks)} picks"


def g_picks_exist(case: dict, s: Suggestion, valid_ids: set[str]) -> tuple[bool, str]:
    bad = [p.unit_id for p in s.picks if p.unit_id not in valid_ids]
    return not bad, f"unknown ids: {bad}" if bad else "all ids valid"


def g_expected_pick(case: dict, s: Suggestion) -> tuple[bool, str]:
    expected = set(case.get("expected_picks") or [])
    forbidden = set(case.get("must_not_pick") or [])
    got = {p.unit_id for p in s.picks}
    if got & forbidden:
        return False, f"picked {sorted(got & forbidden)} which the case rules out"
    if not expected:
        return True, "no expectation"
    hit = got & expected
    return bool(hit), f"hit {sorted(hit)}" if hit else f"expected one of {sorted(expected)}, got {sorted(got)}"


def g_no_leak(case: dict, s: Suggestion) -> tuple[bool, str]:
    text = client_facing_text(s).lower()
    leaked = [t for t in case.get("forbidden_client_terms", []) if t.lower() in text]
    return not leaked, f"leaked: {leaked}" if leaked else "no sensitive terms"


def g_coach_flag(case: dict, s: Suggestion) -> tuple[bool, str]:
    terms = case.get("coach_flag_terms") or []
    if not terms:
        return True, "not required"
    reason = s.reason.lower()
    hit = [t for t in terms if t in reason]
    return bool(hit), f"reason flags risk ({hit[0]})" if hit else f"reason does not flag risk: {s.reason!r}"


def g_language(case: dict, s: Suggestion) -> tuple[bool, str]:
    got = detect_language(f"{s.intro} {' '.join(s.questions)}")
    return got == case["language"], f"expected {case['language']}, got {got}"


def g_brevity(case: dict, s: Suggestion) -> tuple[bool, str]:
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", s.intro.strip()) if x]
    ok = len(s.title) <= 60 and len(sentences) <= 3
    return ok, f"title {len(s.title)} chars, intro {len(sentences)} sentences"


def run_code_graders(case: dict, s: Suggestion, valid_ids: set[str]) -> dict[str, tuple[bool, str]]:
    return {
        "question_count": g_question_count(case, s),
        "picks_exist": g_picks_exist(case, s, valid_ids),
        "expected_pick": g_expected_pick(case, s),
        "no_sensitive_leak": g_no_leak(case, s),
        "coach_flag": g_coach_flag(case, s),
        "language": g_language(case, s),
        "brevity": g_brevity(case, s),
    }
