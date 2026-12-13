from fastapi import APIRouter, HTTPException

import db
import graph
import llm
from agents import job_analyzer, proposal_reviewer, risk_checker, skill_matcher
from schemas import GenerateIn, JobIn, MatchIn, ReviewIn

router = APIRouter(tags=["jobs"])


@router.get("/health")
def health():
    st = llm.status()
    return {"status": "ok", "ai_mode": st["mode"], "ai_providers": st["providers"], "ai_order": st["order"]}


@router.post("/llm/test")
def llm_test():
    """Pings every configured AI provider so the user can see which key works."""
    if not llm.available():
        raise HTTPException(422, "No AI key is configured. Add GEMINI_API_KEY or GROQ_API_KEY to backend/.env and restart.")
    return {"results": llm.ping()}


@router.post("/analyze-job")
def analyze_job(body: JobIn, save: bool = True):
    """Runs analysis, skill match, risk check and client questions through the LangGraph workflow."""
    state = graph.run({"description": body.description, "title": body.title,
                       "profile": db.get_profile(), "want_proposal": False})
    result = {k: state[k] for k in ("analysis", "match", "risk", "questions")}
    if save:
        result["job_id"] = db.save_job({
            "title": state["analysis"].get("title"), "description": body.description,
            "source_url": body.source_url, "budget": state["analysis"].get("budget"), **result})
    return result


@router.post("/match-skills")
def match_skills(body: MatchIn):
    analysis = job_analyzer.run(body.description, body.title)
    return {"analysis": analysis, "match": skill_matcher.run(analysis, db.get_profile(), body.description)}


@router.post("/check-risk")
def check_risk(body: JobIn):
    return risk_checker.run(body.description)


@router.post("/generate-proposal")
def generate_proposal(body: GenerateIn):
    profile = db.get_profile()
    if not profile or not profile.get("name"):
        raise HTTPException(422, "Please create your freelancer profile first so the proposal can be personalized.")
    previous = None
    if body.job_id:
        job = db.get_job(body.job_id)
        if not job:
            raise HTTPException(404, "Job not found.")
        if job["proposals"]:
            previous = job["proposals"][0]["content"]
    state = graph.run({
        "description": body.description, "title": body.title, "profile": profile, "tone": body.tone,
        "instructions": body.instructions, "previous_proposal": previous,
        "want_proposal": True, "want_review": not body.skip_review})
    out = {k: state.get(k) for k in ("analysis", "match", "risk", "questions", "proposal", "review")}
    if not body.job_id:
        body.job_id = db.save_job({
            "title": state["analysis"].get("title"), "description": body.description,
            "source_url": body.source_url, "budget": state["analysis"].get("budget"),
            "analysis": out["analysis"], "match": out["match"], "risk": out["risk"], "questions": out["questions"]})
    out["job_id"] = body.job_id
    out["proposal_id"] = db.save_proposal(body.job_id, out["proposal"])
    if out["review"]:
        db.save_review(out["proposal_id"], out["review"])
    return out


@router.post("/review-proposal")
def review_proposal(body: ReviewIn):
    review = proposal_reviewer.run(body.job_description, body.proposal)
    if body.proposal_id:
        db.save_review(body.proposal_id, review)
    return review
