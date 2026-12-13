"""LangGraph workflow coordinating the specialized agents (FR-10, SRS section 5).

analyze ─┬─> risk ──────┐
         ├─> match ─────┼─> gate ─> [write ─> review] ─> END
         └─> questions ─┘
(risk, match and questions run in parallel after analysis; the proposal branch is optional)
"""
from typing import Optional, TypedDict

from langgraph.graph import END, StateGraph

from agents import job_analyzer, proposal_reviewer, proposal_writer, question_generator, risk_checker, skill_matcher


class State(TypedDict, total=False):
    description: str
    title: Optional[str]
    profile: Optional[dict]
    tone: str
    instructions: Optional[str]
    previous_proposal: Optional[str]
    want_proposal: bool
    want_review: bool
    analysis: dict
    match: dict
    risk: dict
    questions: list
    proposal: str
    review: dict
    ready: bool


def n_analyze(s: State) -> State:
    return {"analysis": job_analyzer.run(s["description"], s.get("title"))}


def n_risk(s: State) -> State:
    return {"risk": risk_checker.run(s["description"])}


def n_match(s: State) -> State:
    return {"match": skill_matcher.run(s["analysis"], s.get("profile"), s.get("description"))}


def n_questions(s: State) -> State:
    return {"questions": question_generator.run(s["description"], s["analysis"])}


def n_write(s: State) -> State:
    return {"proposal": proposal_writer.run(
        s["analysis"], s["match"], s.get("profile") or {}, s.get("tone", "professional"),
        s.get("instructions"), s.get("previous_proposal"))}


def n_review(s: State) -> State:
    return {"review": proposal_reviewer.run(s["description"], s["proposal"])}


def n_gate(_: State) -> State:
    """Join point: waits for risk, match and questions before the optional proposal branch."""
    return {"ready": True}


def after_gate(s: State) -> str:
    return "write" if s.get("want_proposal") else END


def after_write(s: State) -> str:
    return "review" if s.get("want_review", True) else END


def build():
    g = StateGraph(State)
    for name, fn in [("analyze", n_analyze), ("risk", n_risk), ("match", n_match), ("questions", n_questions),
                     ("gate", n_gate), ("write", n_write), ("review", n_review)]:
        g.add_node(name, fn)
    g.set_entry_point("analyze")
    for branch in ("risk", "match", "questions"):
        g.add_edge("analyze", branch)
    g.add_edge(["risk", "match", "questions"], "gate")
    g.add_conditional_edges("gate", after_gate, {"write": "write", END: END})
    g.add_conditional_edges("write", after_write, {"review": "review", END: END})
    g.add_edge("review", END)
    return g.compile()


WORKFLOW = build()


def run(state: State) -> State:
    return WORKFLOW.invoke(state)
