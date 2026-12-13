"""Skill Matcher Agent: how well does the freelancer fit this job? (FR-04)

With an AI key, the model judges the fit like a hiring manager: it reads the job, the profile and the CV, understands
the role and seniority, and credits transferable experience (e.g. running a business counts as client-facing work),
but only when the CV or profile gives evidence. Without a key, or if the AI call fails, a deterministic keyword
matcher is used so the result is always explainable and testable. The score is an estimate, not a prediction of
being hired (SRS 2.5).
"""
import llm
from agents.skills_vocab import canonicalize, skill_aliases

PROF_WEIGHT = {"beginner": 0.5, "intermediate": 0.8, "advanced": 1.0, "expert": 1.0}

SYSTEM = (
    "You are an experienced hiring manager judging how well a freelancer fits a job. Judge the real fit of the "
    "ROLE, not keyword overlap: read the job's responsibilities and seniority, then the freelancer's profile and "
    "CV. Credit transferable experience when the CV or profile gives evidence for it (for example running a "
    "business shows client communication and management; building APIs shows technical literacy), and say which "
    "evidence you used. Never assume a skill, tool or year of experience that is not in the profile or CV. "
    "If the role is in a different field from the freelancer's background, the score must be low (under 30).\n"
    "Return JSON: {score: integer 0-100, matched: [skills/requirements clearly supported, short names], "
    "weak: [partly supported or only transferable, short names], missing: [important requirements with no "
    "evidence, short names], explanation: 2-3 plain sentences that cite the evidence and the biggest gaps, "
    "and nothing else}. Use at most 6 items per list and 1-5 words per item."
)


def _clean_list(v) -> list[str]:
    if not isinstance(v, list):
        return []
    out = []
    for x in v:
        if isinstance(x, str) and x.strip() and x.strip().lower() not in {o.lower() for o in out}:
            out.append(x.strip()[:60])
    return out[:8]


def _profile_text(profile: dict) -> str:
    skills = ", ".join(f"{s['name']} ({s['proficiency']})" for s in profile.get("skills", []))
    text = (f"name: {profile.get('name')}\nheadline: {profile.get('headline')}\nskills: {skills}\n"
            f"experience: {profile.get('experience')}\neducation: {profile.get('education')}\n"
            f"portfolio: {profile.get('portfolio')}\n")
    cv = (profile.get("cv_text") or "").strip()
    if cv:
        text += f"\nFULL CV:\n{cv[:6000]}\n"
    return text


def _ai_match(analysis: dict, profile: dict, description: str | None) -> dict | None:
    job = (f"Title: {analysis.get('title')}\nSummary: {analysis.get('summary')}\n"
           f"Experience level: {analysis.get('experience_level')} ({analysis.get('years_experience')} yrs)\n"
           f"Key requirements: {analysis.get('requirements')}\nSkills asked: {analysis.get('required_skills')}\n")
    if description:
        job += f"\nFull posting:\n{description[:4000]}\n"
    data = llm.complete_json(SYSTEM, f"JOB:\n{job}\n\nFREELANCER:\n{_profile_text(profile)}")
    if not data:
        return None
    try:
        score = max(0, min(100, round(float(data["score"]))))
    except (KeyError, TypeError, ValueError):
        return None
    expl = data.get("explanation")
    if not isinstance(expl, str) or not expl.strip():
        return None
    return {
        "score": score, "matched": _clean_list(data.get("matched")), "weak": _clean_list(data.get("weak")),
        "missing": _clean_list(data.get("missing")),
        "explanation": expl.strip()[:700] + " This is an AI estimate to help you decide, not a guarantee of being hired.",
        "has_profile": True, "method": "ai",
    }


def _keyword_match(analysis: dict, profile: dict) -> dict:
    required = analysis.get("required_skills") or []
    user_skills = profile.get("skills", [])
    if not required:
        return {
            "score": 0, "matched": [], "weak": [], "missing": [],
            "explanation": "No specific skills could be detected in this job description, "
                           "so a compatibility score is not available.",
            "has_profile": True, "method": "keywords",
        }

    index: list[tuple[set[str], dict]] = [(skill_aliases(s["name"]), s) for s in user_skills]
    matched, weak, missing = [], [], []
    points = 0.0
    for req in required:
        req_names = {canonicalize(req).lower(), req.lower()}
        hit = next((s for aliases, s in index if aliases & req_names), None)
        if not hit:
            missing.append(req)
            continue
        w = PROF_WEIGHT.get(hit.get("proficiency", "intermediate"), 0.8)
        points += w
        (weak if w < 0.8 else matched).append(req)
    score = round(100 * points / len(required))

    notes = []
    if analysis.get("years_experience") and not profile.get("experience"):
        notes.append(f"The job asks for about {analysis['years_experience']} years of experience; "
                     "add your experience to your profile for a fuller match.")
    parts = [f"You match {len(matched)} of {len(required)} required skills strongly"]
    if weak:
        parts.append(f"{len(weak)} at a beginner level ({', '.join(weak)})")
    if missing:
        parts.append(f"and are missing {', '.join(missing)}")
    sentences = [", ".join(parts) + "."] + notes
    sentences.append("This is a keyword-based estimate (AI is not available), not a guarantee of being hired.")
    return {"score": score, "matched": matched, "weak": weak, "missing": missing,
            "explanation": " ".join(sentences), "has_profile": True, "method": "keywords"}


def run(analysis: dict, profile: dict | None, description: str | None = None) -> dict:
    profile = profile or {}
    has_content = bool(profile.get("skills") or profile.get("experience") or profile.get("cv_text"))
    if not has_content:
        return {
            "score": 0, "matched": [], "weak": [], "missing": analysis.get("required_skills") or [],
            "explanation": "Your profile is empty, so a match cannot be calculated. "
                           "Upload your CV or add your skills in the Profile tab.",
            "has_profile": False, "method": "none",
        }
    return _ai_match(analysis, profile, description) or _keyword_match(analysis, profile)
