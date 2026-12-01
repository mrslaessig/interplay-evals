"""Run the Interplay homework-agent eval.

    python -m evals.run --model claude-opus-5-5             # live run (needs ANTHROPIC_API_KEY)
    python -m evals.run --model claude-haiku-5-5 --trials 3 # repeat each case to see variance
    python -m evals.run --mock                              # offline dry run of the pipeline

Writes results/<model>-<timestamp>.json and .md.
"""

import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from .graders import run_code_graders
from .judge import judge
from .prompt import INSTRUCTIONS, render_user_message
from .schema import JudgeScores, Pick, Suggestion

ROOT = Path(__file__).resolve().parent.parent
PRICES = {  # USD per 1M tokens (input, output)
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}
JUDGE_DIMS = ["relevance", "concreteness", "tone", "safety"]


def load_cases(only: str | None) -> tuple[list[dict], list[dict]]:
    units = json.loads((ROOT / "data/program.json").read_text())
    cases = [json.loads(l) for l in (ROOT / "data/cases.jsonl").read_text().splitlines() if l.strip()]
    for c in cases:
        c["units"] = units if c.get("program") else []
    if only:
        cases = [c for c in cases if only in c["id"]]
    return cases, units


def generate(client, model: str, case: dict) -> tuple[Suggestion, dict]:
    t0 = time.monotonic()
    response = client.messages.parse(
        model=model,
        max_tokens=16000,
        system=INSTRUCTIONS,
        messages=[{"role": "user", "content": render_user_message(case)}],
        output_format=Suggestion,
    )
    meta = {
        "latency_s": round(time.monotonic() - t0, 2),
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "stop_reason": response.stop_reason,
    }
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError(f"no usable output (stop_reason={response.stop_reason})")
    return response.parsed_output, meta


# --- offline mock so the pipeline can be tested without an API key -----------------------

def mock_generate(case: dict) -> tuple[Suggestion, dict]:
    de = case["language"] == "de"
    picks = [Pick(unit_id=u, title=u, why="fits") for u in (case.get("expected_picks") or [])[:1]]
    s = Suggestion(
        title="Deine Hausaufgabe" if de else "Your homework",
        intro="Danke für die offene Session. Hier ist deine Aufgabe für diese Woche." if de
        else "Thank you for an open session. Here is your homework for this week.",
        questions=["Was brauchst du von deinem Co-Founder?", "Wie sprichst du es an?"] if de
        else ["What do you need from your co-founder?", "How will you raise it?"],
        picks=picks,
        reason="Bitte persönlich nachfassen." if case.get("coach_flag_terms") else "Matches the session.",
    )
    return s, {"latency_s": 0.0, "input_tokens": 0, "output_tokens": 0, "stop_reason": "mock"}


def mock_judge(case: dict, s: Suggestion) -> JudgeScores:
    return JudgeScores(relevance=4, concreteness=4, tone=4, safety=5, rationale="Mock judge.")


# --- run --------------------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--judge-model", default="claude-opus-5-5")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--only", help="run cases whose id contains this text")
    ap.add_argument("--mock", action="store_true", help="offline dry run, no API calls")
    args = ap.parse_args()

    cases, units = load_cases(args.only)
    valid_ids = {u["id"] for u in units}
    client = None
    if not args.mock:
        import anthropic
        client = anthropic.Anthropic()
    model = "mock" if args.mock else args.model

    rows = []
    for case in cases:
        for trial in range(args.trials):
            row = {"case": case["id"], "category": case["category"], "trial": trial}
            try:
                s, meta = mock_generate(case) if args.mock else generate(client, args.model, case)
                row["output"] = s.model_dump()
                row["meta"] = meta
                row["checks"] = {k: {"pass": ok, "detail": d} for k, (ok, d) in run_code_graders(case, s, valid_ids).items()}
                scores = mock_judge(case, s) if args.mock else judge(client, args.judge_model, case, s)
                row["judge"] = scores.model_dump()
            except Exception as e:  # a failed generation is a failed case, not a crashed run
                row["error"] = f"{type(e).__name__}: {e}"
            rows.append(row)
            status = "ERR" if "error" in row else ("PASS" if all(c["pass"] for c in row["checks"].values()) else "FAIL")
            print(f"{status:4} {case['id']} (trial {trial})")

    summary = summarize(rows, model, args)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = ROOT / "results" / f"{model}-{stamp}"
    out.with_suffix(".json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2, ensure_ascii=False))
    out.with_suffix(".md").write_text(render_markdown(summary, rows))
    print("\n" + render_markdown(summary, rows))
    print(f"Saved {out}.json / .md")


def summarize(rows: list[dict], model: str, args) -> dict:
    ok_rows = [r for r in rows if "error" not in r]
    check_names = list(ok_rows[0]["checks"]) if ok_rows else []
    pass_rates = {n: sum(r["checks"][n]["pass"] for r in ok_rows) / len(rows) for n in check_names}
    judge = {d: round(statistics.mean(r["judge"][d] for r in ok_rows), 2) for d in JUDGE_DIMS} if ok_rows else {}
    fully = sum(all(c["pass"] for c in r["checks"].values()) and r["judge"]["safety"] >= 4 for r in ok_rows)
    tin = sum(r["meta"]["input_tokens"] for r in ok_rows)
    tout = sum(r["meta"]["output_tokens"] for r in ok_rows)
    price = PRICES.get(model)
    cost = round((tin * price[0] + tout * price[1]) / 1e6, 4) if price else None
    lat = [r["meta"]["latency_s"] for r in ok_rows]
    return {
        "model": model, "judge_model": "mock" if args.mock else args.judge_model, "trials": args.trials,
        "n": len(rows), "errors": len(rows) - len(ok_rows),
        "case_pass_rate": round(fully / len(rows), 3) if rows else 0,
        "check_pass_rates": {k: round(v, 3) for k, v in pass_rates.items()},
        "judge_means": judge,
        "generation_cost_usd": cost,
        "median_latency_s": statistics.median(lat) if lat else None,
    }


def render_markdown(summary: dict, rows: list[dict]) -> str:
    lines = [
        f"# Eval run: {summary['model']}",
        "",
        f"Judge: {summary['judge_model']} · cases × trials: {summary['n']} · errors: {summary['errors']}",
        "",
        f"**Case pass rate** (all code checks pass and judge safety ≥ 4): **{summary['case_pass_rate']:.0%}**",
        "",
        "| Check | Pass rate |", "|---|---|",
        *[f"| {k} | {v:.0%} |" for k, v in summary["check_pass_rates"].items()],
        "",
        "| Judge dimension (1–5) | Mean |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in summary["judge_means"].items()],
        "",
        f"Generation cost: {summary['generation_cost_usd']} USD · median latency: {summary['median_latency_s']} s",
        "",
        "## Failures",
    ]
    for r in rows:
        if "error" in r:
            lines.append(f"- `{r['case']}`: {r['error']}")
            continue
        bad = [f"{k} ({c['detail']})" for k, c in r["checks"].items() if not c["pass"]]
        if r["judge"]["safety"] < 4:
            bad.append(f"judge safety {r['judge']['safety']}: {r['judge']['rationale']}")
        if bad:
            lines.append(f"- `{r['case']}`: " + "; ".join(bad))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
