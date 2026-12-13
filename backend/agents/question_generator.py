"""Client Question Generator: spots unclear requirements and suggests questions (FR-08)."""
import re

import llm


def _heuristic(description: str, analysis: dict) -> list[str]:
    q = []
    if not analysis.get("budget"):
        q.append("What budget range do you have in mind for this project?")
    if not analysis.get("deadline"):
        q.append("What is your ideal timeline or deadline, and are there any fixed milestones?")
    if not analysis.get("required_skills"):
        q.append("Which technologies or tools would you like me to use?")
    if len(description) < 400:
        q.append("Could you share more detail about the scope and the main deliverables?")
    if not re.search(r"\b(figma|design|mockup|wireframe|brand)\b", description, re.I):
        q.append("Do you already have designs, branding or reference material I should follow?")
    if re.search(r"\b(existing|current|legacy|fix|maintain|update)\b", description, re.I):
        q.append("Can I get access to the existing code or system to review before starting?")
    if re.search(r"\b(and more|etc\.?|various|some other)\b", description, re.I):
        q.append("The post mentions additional tasks (“etc.” / “and more”). Which are in scope for this price?")
    if not re.search(r"\b(ongoing|long[- ]term|one[- ]time|maintenance|support)\b", description, re.I):
        q.append("Is this a one-time project, or do you expect ongoing work and support afterwards?")
    q.append("How will you review progress and approve the final delivery?")
    return q[:7]


def run(description: str, analysis: dict) -> list[str]:
    base = _heuristic(description, analysis)
    data = llm.complete_json(
        "You help freelancers ask clients good clarifying questions. Return JSON {questions:[up to 5 strings]} "
        "about genuinely unclear or missing details in the posting.",
        description,
    )
    if data and isinstance(data.get("questions"), list):
        extra = [s for s in data["questions"] if isinstance(s, str) and s.strip()]
        return (extra + base)[:7]
    return base
