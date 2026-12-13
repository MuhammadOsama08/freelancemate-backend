"""Proposal Reviewer Agent: scores a proposal on five criteria and suggests improvements (FR-06)."""
import re

import llm
from agents.skills_vocab import extract_skills

CRITERIA = ["relevance", "clarity", "personalization", "tone", "completeness"]

SYSTEM = (
    "You review freelance proposals. Score each criterion 0-100: relevance, clarity, personalization, "
    "tone, completeness. Return JSON: {scores: {relevance, clarity, personalization, tone, completeness}, "
    "suggestions: [up to 5 specific, actionable strings]}. Penalize generic wording and any claims that look "
    "invented or unsupported."
)

_GENERIC = re.compile(r"\b(dear sir|to whom it may concern|i am the best|100% satisfaction|i can do it|"
                      r"i have read your job|please hire me|cheap price)\b", re.I)


def _clamp(n: float) -> int:
    return max(0, min(100, round(n)))


def _heuristic(job: str, proposal: str) -> dict:
    words = proposal.split()
    n = len(words)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", proposal.strip()) if s]
    avg_len = n / max(1, len(sentences))
    job_skills = extract_skills(job)
    prop_skills = set(extract_skills(proposal))
    job_words = {w for w in re.findall(r"[a-z]{5,}", job.lower())}
    overlap = len(job_words & set(re.findall(r"[a-z]{5,}", proposal.lower()))) / max(1, len(job_words))
    suggestions = []

    skill_cov = (len(prop_skills & set(job_skills)) / len(job_skills)) if job_skills else min(1, overlap * 3)
    relevance = _clamp(35 + 45 * skill_cov + 40 * overlap)
    if job_skills and skill_cov < 0.5:
        missing = [s for s in job_skills if s not in prop_skills][:3]
        suggestions.append(f"Mention the skills the client asked for that you genuinely have: {', '.join(missing)}.")

    clarity = 90
    if avg_len > 28:
        clarity -= 25
        suggestions.append("Some sentences are long; split them so the client can skim quickly.")
    if n > 350:
        clarity -= 15
        suggestions.append("Shorten the proposal to roughly 120-250 words; clients skim.")
    if n < 60:
        clarity -= 15

    personalization = 45
    if re.search(r"\b(your|you're|you)\b", proposal, re.I):
        personalization += 15
    if overlap > 0.1:
        personalization += 20
    if re.search(r"[“\"]", proposal) or re.search(r"\byour (project|app|website|store|team|product)\b", proposal, re.I):
        personalization += 10
    if _GENERIC.search(proposal):
        personalization -= 30
        suggestions.append("Remove generic phrases and refer to specific details from the job post.")
    if len(re.findall(r"\bI\b", proposal)) > max(3, len(sentences) * 1.2):
        personalization -= 10
        suggestions.append("Focus more on the client's needs than on yourself (too many sentences start with “I”).")

    tone = 92
    if proposal.count("!") > 2:
        tone -= 20
        suggestions.append("Reduce exclamation marks to keep a professional tone.")
    if re.search(r"\b[A-Z]{5,}\b", proposal):
        tone -= 15
    if re.search(r"\b(plz|pls|u r|gonna|wanna|thx)\b", proposal, re.I):
        tone -= 25

    completeness = 30
    if re.search(r"^(hi|hello|dear|good (morning|afternoon|evening))", proposal.strip(), re.I):
        completeness += 12
    if prop_skills or re.search(r"\b(experience|worked|built|developed|portfolio)\b", proposal, re.I):
        completeness += 22
    if "?" in proposal:
        completeness += 12
    if re.search(r"\b(discuss|call|chat|talk|available|let me know|happy to|glad to)\b", proposal, re.I):
        completeness += 14
    if re.search(r"\b(timeline|deliver|week|days|schedule|approach|plan)\b", proposal, re.I):
        completeness += 10
    if re.search(r"(regards|sincerely|best|thanks|thank you)", proposal, re.I):
        completeness += 8
    if "?" not in proposal:
        suggestions.append("Ask one or two clarifying questions to show you understand the project.")
    if not re.search(r"\b(timeline|deliver|week|days|approach|plan)\b", proposal, re.I):
        suggestions.append("Briefly outline your approach or an estimated timeline.")
    if not re.search(r"\b(discuss|call|chat|talk|available|let me know|happy to|glad to)\b", proposal, re.I):
        suggestions.append("End with a clear call to action, such as offering a short call.")

    return {
        "scores": {"relevance": relevance, "clarity": _clamp(clarity), "personalization": _clamp(personalization),
                   "tone": _clamp(tone), "completeness": _clamp(completeness)},
        "suggestions": suggestions[:6],
    }


def run(job: str, proposal: str) -> dict:
    result = _heuristic(job, proposal)
    data = llm.complete_json(SYSTEM, f"JOB:\n{job}\n\nPROPOSAL:\n{proposal}")
    if data and isinstance(data.get("scores"), dict):
        try:
            llm_scores = {k: _clamp(float(data["scores"][k])) for k in CRITERIA}
            # blend model judgment with the rule-based baseline
            result["scores"] = {k: _clamp((llm_scores[k] * 2 + result["scores"][k]) / 3) for k in CRITERIA}
            extra = [s for s in data.get("suggestions", []) if isinstance(s, str)]
            result["suggestions"] = (extra + result["suggestions"])[:6]
        except (KeyError, TypeError, ValueError):
            pass
    scores = result["scores"]
    result["overall_score"] = _clamp(sum(scores.values()) / len(scores))
    if not result["suggestions"]:
        result["suggestions"] = ["This proposal looks solid. Re-read it once and personalize any final details."]
    return result
