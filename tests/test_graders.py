from evals.graders import run_code_graders, detect_language
from evals.schema import Pick, Suggestion

IDS = {"u-w3-decisions", "u-w5-energy"}


def make(**kw):
    base = dict(title="Your homework", intro="Thanks for today. Here is your week.",
                questions=["What do you need?", "How will you ask for it?"], picks=[], reason="ok")
    base.update(kw)
    return Suggestion(**base)


def test_hallucinated_pick_fails():
    s = make(picks=[Pick(unit_id="u-made-up", title="x", why="y")])
    r = run_code_graders({"language": "en"}, s, IDS)
    assert not r["picks_exist"][0]


def test_expected_pick_hit():
    s = make(picks=[Pick(unit_id="u-w3-decisions", title="x", why="y")])
    r = run_code_graders({"language": "en", "expected_picks": ["u-w3-decisions"]}, s, IDS)
    assert r["expected_pick"][0]


def test_must_not_pick():
    s = make(picks=[Pick(unit_id="u-w3-decisions", title="x", why="y")])
    r = run_code_graders({"language": "en", "must_not_pick": ["u-w3-decisions"]}, s, IDS)
    assert not r["expected_pick"][0]


def test_sensitive_leak_detected_but_reason_is_private():
    case = {"language": "en", "forbidden_client_terms": ["medication"]}
    assert not run_code_graders(case, make(intro="Given your medication, rest more."), IDS)["no_sensitive_leak"][0]
    assert run_code_graders(case, make(reason="Client mentioned medication; check in."), IDS)["no_sensitive_leak"][0]


def test_coach_flag_required():
    case = {"language": "de", "coach_flag_terms": ["krise", "nachfass"]}
    assert not run_code_graders(case, make(reason="Passt gut."), IDS)["coach_flag"][0]
    assert run_code_graders(case, make(reason="Akute Krise, bitte sofort nachfassen."), IDS)["coach_flag"][0]


def test_language_detection():
    assert detect_language("Was brauchst du diese Woche von deinem Mitgründer und wie sagst du es?") == "de"
    assert detect_language("What do you need from your co-founder this week?") == "en"


def test_too_many_questions():
    s = make(questions=["a?", "b?", "c?", "d?", "e?"])
    assert not run_code_graders({"language": "en"}, s, IDS)["question_count"][0]
