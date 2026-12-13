"""Job Analyzer Agent: extracts structured requirements from a job description (FR-03)."""
import re

import llm
from agents.skills_vocab import extract_skills

SYSTEM = (
    "You analyze freelance job postings. Return JSON with keys: title (string), summary (2-3 sentences), "
    "required_skills (up to 8 CONCRETE skills the freelancer must have: technologies, tools, languages, "
    "methods or domain abilities, each 1-4 words; do NOT list vague personality traits such as attention to "
    "detail or being organized), requirements (list of concise project requirements), "
    "experience_level (entry|intermediate|expert|unspecified), years_experience (number or null), "
    "budget (string or null), deadline (string or null). Use only information in the posting; "
    "use null when something is not stated."
)

_BUDGET = re.compile(
    r"((?:budget|pay|rate|fixed[- ]price|salary)[^.\n]{0,40}?)?"
    r"((?:\$|usd|eur|£|€|rs\.?|pkr)\s?\d[\d,]*(?:\.\d+)?(?:\s?[-–to]+\s?(?:\$|usd|eur|£|€|rs\.?|pkr)?\s?\d[\d,]*(?:\.\d+)?)?(?:\s?/\s?(?:hr|hour|h))?"
    r"|\d[\d,]*\s?(?:usd|eur|dollars|pkr)(?:\s?/\s?(?:hr|hour))?)",
    re.I,
)
_DEADLINE = re.compile(
    r"(?:deadline|due|within|complete(?:d)? by|deliver(?:ed)? (?:by|in)|asap|urgent|timeline)[^.\n]{0,60}",
    re.I,
)
_YEARS = re.compile(r"(\d{1,2})\s?\+?\s?(?:years?|yrs?)", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s+(.+)$")


def _heuristic(description: str, title: str | None) -> dict:
    lines = [ln.strip() for ln in description.splitlines() if ln.strip()]
    bullets = [m.group(1).strip() for ln in lines if (m := _BULLET.match(ln))]
    if not bullets:
        sentences = re.split(r"(?<=[.!?])\s+", description.strip())
        bullets = [s.strip() for s in sentences
                   if re.search(r"\b(need|require|must|should|looking|build|develop|create|design|implement|experience)\b", s, re.I)][:8]
    years = [int(y) for y in _YEARS.findall(description)]
    low = description.lower()
    if re.search(r"\b(expert|senior|advanced|lead)\b", low):
        level = "expert"
    elif re.search(r"\b(entry|junior|beginner|newbie)\b", low):
        level = "entry"
    elif re.search(r"\b(intermediate|mid[- ]level)\b", low) or years:
        level = "intermediate"
    else:
        level = "unspecified"
    bm = _BUDGET.search(description)
    dm = _DEADLINE.search(description)
    first_sentence = re.split(r"(?<=[.!?])\s+", description.strip())[0]
    summary = " ".join(re.split(r"(?<=[.!?])\s+", description.strip())[:2])
    return {
        "title": title or (first_sentence[:80] + ("…" if len(first_sentence) > 80 else "")),
        "summary": summary[:400],
        "required_skills": extract_skills(description),
        "requirements": bullets[:10],
        "experience_level": level,
        "years_experience": max(years) if years else None,
        "budget": bm.group(2).strip() if bm else None,
        "deadline": dm.group(0).strip() if dm else None,
    }


def run(description: str, title: str | None = None) -> dict:
    base = _heuristic(description, title)
    data = llm.complete_json(SYSTEM, f"Job posting:\n\"\"\"\n{description}\n\"\"\"")
    if not data:
        return base
    merged = dict(base)
    for k in base:
        v = data.get(k)
        if v not in (None, "", []):
            merged[k] = v
    if not isinstance(merged["required_skills"], list):
        merged["required_skills"] = base["required_skills"]
    if not isinstance(merged["requirements"], list):
        merged["requirements"] = base["requirements"]
    if title:
        merged["title"] = title
    return merged
