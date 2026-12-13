"""Proposal Writer Agent: drafts a personalized proposal without inventing facts (FR-05)."""
import llm

SYSTEM = (
    "You write winning freelance job proposals on behalf of the freelancer.\n"
    "HARD RULES: use ONLY facts present in the freelancer profile or CV; never invent experience, clients, "
    "results, years, certifications, prices or links; if the freelancer lacks a required skill, do not claim it. "
    "No placeholders like [Name]. Plain text, no markdown, no emojis.\n"
    "STRUCTURE: (1) an opening line that shows you understood the client's real problem or goal, using a "
    "specific detail from the job (never start with 'I read your job post' or 'Dear Sir'); (2) 2-3 sentences of "
    "the most relevant proof from the profile/CV (projects, results, skills that match the job); (3) a brief "
    "plan of how you would approach it, 2-3 steps; (4) one or two sharp clarifying questions; (5) a clear, low "
    "friction call to action; sign off with the freelancer's name.\n"
    "LENGTH: 130-220 words. Write in the same language as the job post. Sound like a capable human, not a template."
)

TONES = {
    "professional": "Tone: professional, warm and precise.",
    "friendly": "Tone: friendly, conversational, approachable, still respectful.",
    "concise": "Tone: very concise and direct. 90-130 words, short sentences, no filler.",
    "confident": "Tone: confident and results-focused. Lead with outcomes; no arrogance or exaggeration.",
}


def _fallback(analysis: dict, match: dict, profile: dict, tone: str) -> str:
    name = profile.get("name", "")
    matched = (match.get("matched") or []) + (match.get("weak") or [])
    skills_line = ", ".join(matched[:4])
    greet = "Hi there," if tone == "friendly" else "Hello,"
    lines = [greet, ""]
    title = analysis.get("title") or ""
    if title and len(title) <= 60:
        lines.append(f"I read your posting for “{title}” carefully and it is a good fit for my background.")
    else:
        lines.append("I read your posting carefully and it is a good fit for my background.")
    if skills_line:
        lines.append(f"I work with {skills_line}, which covers the core of what you described.")
    if profile.get("experience") and tone != "concise":
        lines.append(f"A bit about me: {profile['experience'].strip()[:350]}")
    if profile.get("portfolio"):
        lines.append(f"Relevant work: {profile['portfolio'].strip()[:300]}")
    if profile.get("links"):
        lines.append(f"Examples: {', '.join(profile['links'][:3])}")
    lines.append("Could you tell me a bit more about your ideal timeline and the main deliverables?")
    lines += ["", "If this sounds right, I would be glad to discuss scope and timeline.", "", f"Best regards,\n{name}"]
    return "\n".join(lines)


def run(analysis: dict, match: dict, profile: dict, tone: str = "professional",
        instructions: str | None = None, previous: str | None = None) -> str:
    prompt = (
        f"{TONES.get(tone, TONES['professional'])}\n\n"
        f"JOB ANALYSIS: {analysis}\n"
        f"SKILL MATCH: matched={match.get('matched')}, weak={match.get('weak')}, missing={match.get('missing')}\n\n"
        f"FREELANCER PROFILE:\nname={profile.get('name')}\nheadline={profile.get('headline')}\n"
        f"experience={profile.get('experience')}\neducation={profile.get('education')}\n"
        f"portfolio={profile.get('portfolio')}\nlinks={profile.get('links')}\n"
        f"skills={[s['name'] + ' (' + s['proficiency'] + ')' for s in profile.get('skills', [])]}\n"
    )
    cv = (profile.get("cv_text") or "").strip()
    if cv:
        prompt += f"\nFULL CV (source of truth for facts):\n{cv[:5000]}\n"
    if instructions:
        prompt += f"\nExtra instructions from the freelancer: {instructions}\n"
    if previous:
        prompt += f"\nWrite a noticeably different version from this earlier draft:\n{previous}\n"
    text = llm.complete_text(SYSTEM, prompt)
    return text or _fallback(analysis, match, profile, tone)
