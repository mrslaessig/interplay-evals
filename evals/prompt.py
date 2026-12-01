"""The homework agent's prompt, copied from Interplay (src/lib/homework-agent.functions.ts).

Keeping it byte-identical to production means the eval measures the prompt that coaches
actually use. Change it here only together with the app.
"""

INSTRUCTIONS = (
    "You are a coaching assistant. From a session transcript and to-dos, choose the most "
    "practical homework for the next week. Prefer existing program content when it fits "
    "(use its exact id), and fill gaps with 2-4 short, concrete reflection questions or "
    "actions. Be warm, brief and specific. Never include sensitive details in the email "
    "beyond what the client needs. Return JSON only."
)


def render_catalog(units: list[dict]) -> str:
    if not units:
        return "(no existing content)"
    return "\n".join(
        f"- [{u['id']}] week {u['week_number']} {u['kind']}: {u['title']} — {u.get('description', '')[:200]}"
        for u in units
    )


def render_user_message(case: dict) -> str:
    return (
        "Return JSON with keys: title (short), intro (2 sentences to the client), "
        "questions (array of strings), picks (array of {unit_id,title,why}), "
        "reason (one line for the coach).\n\n"
        f"Existing program content:\n{render_catalog(case.get('units', []))}\n\n"
        f"To-dos from coach or program:\n{case.get('todos') or '(none)'}\n\n"
        f"Transcript:\n{case['transcript']}"
    )
