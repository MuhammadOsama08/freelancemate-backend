import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
for _k in ("LLM_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
    os.environ[_k] = ""  # force offline mode for deterministic tests
os.environ["DB_PATH"] = str(Path(tempfile.mkdtemp()) / "test.db")

import pytest
from fastapi.testclient import TestClient

import config
config.LLM_API_KEY = config.GEMINI_API_KEY = config.GROQ_API_KEY = ""
config.DB_PATH = os.environ["DB_PATH"]

import io

import httpx

import llm
from agents import cv_parser, job_analyzer, proposal_reviewer, risk_checker, skill_matcher
from main import app

JOB = """We need a developer to build a Chrome extension with Python FastAPI backend.
- Must know Python and JavaScript
- Experience with REST APIs and SQL databases
- 3+ years of experience
Budget: $500-$800. Deadline: within 3 weeks."""

SCAM = """EARN $500 PER DAY, no experience needed! Pay a registration fee of $50 first.
Contact us on Telegram to continue the interview. Send your bank account details. URGENT!"""

PROFILE = {
    "name": "Hamza", "headline": "Python developer",
    "experience": "Built REST APIs with FastAPI for two years.",
    "skills": [{"name": "Python", "proficiency": "expert"}, {"name": "JavaScript", "proficiency": "beginner"},
               {"name": "SQL", "proficiency": "advanced"}],
}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


# ---- unit: agents ----
def test_job_analyzer_extracts_fields():
    a = job_analyzer.run(JOB)
    assert {"Python", "JavaScript", "REST APIs", "SQL", "Chrome Extensions"} <= set(a["required_skills"])
    assert a["years_experience"] == 3
    assert "$500" in a["budget"]
    assert "3 weeks" in a["deadline"]
    assert len(a["requirements"]) >= 3


def test_skill_matcher_score_and_gaps():
    a = job_analyzer.run(JOB)
    m = skill_matcher.run(a, PROFILE)
    assert 0 < m["score"] < 100
    assert "Python" in m["matched"]
    assert "JavaScript" in m["weak"]  # beginner proficiency
    assert "Chrome Extensions" in m["missing"]


def test_skill_matcher_without_profile():
    m = skill_matcher.run(job_analyzer.run(JOB), None)
    assert m["score"] == 0 and m["has_profile"] is False


def test_risk_checker_flags_and_disclaimer():
    r = risk_checker.run(SCAM)
    assert r["level"] == "high" and len(r["flags"]) >= 3
    assert "not proof" in r["disclaimer"]
    assert risk_checker.run(JOB)["level"] == "low"


def test_reviewer_ranks_good_above_bad():
    good = ("Hello, I read your post about the Chrome extension with a FastAPI backend. I have built REST APIs "
            "in Python and can deliver in three weeks. Could you share the target sites? Happy to discuss on a call. "
            "Best regards, Hamza")
    bad = "Dear sir I am the best!!! I CAN DO IT plz hire me!!!"
    g, b = proposal_reviewer.run(JOB, good), proposal_reviewer.run(JOB, bad)
    assert g["overall_score"] > b["overall_score"] + 20
    assert set(g["scores"]) == {"relevance", "clarity", "personalization", "tone", "completeness"}
    assert b["suggestions"]


# ---- integration: API + LangGraph + DB ----
def test_validation_errors(client):
    r = client.post("/analyze-job", json={"description": "too short"})
    assert r.status_code == 422 and "too short" in r.json()["detail"]
    assert client.post("/analyze-job", json={"description": "a" * 100}).status_code == 422


def test_proposal_requires_profile(client):
    r = client.post("/generate-proposal", json={"description": JOB})
    assert r.status_code == 422 and "profile" in r.json()["detail"].lower()


def test_full_flow(client):
    assert client.post("/profile", json=PROFILE).status_code == 200
    assert {s["name"] for s in client.get("/profile").json()["skills"]} == {"Python", "JavaScript", "SQL"}

    r = client.post("/analyze-job", json={"description": JOB})
    assert r.status_code == 200
    body = r.json()
    assert body["match"]["score"] > 0 and body["risk"]["level"] == "low" and body["questions"]

    g = client.post("/generate-proposal", json={"description": JOB, "job_id": body["job_id"]})
    assert g.status_code == 200
    out = g.json()
    assert "Hamza" in out["proposal"] and out["review"]["overall_score"] > 0
    # proposal must not claim skills the freelancer lacks
    assert "Chrome Extensions" not in out["proposal"].split("I work with")[-1].split(".")[0]

    jid = body["job_id"]
    detail = client.get(f"/history/{jid}").json()
    assert detail["proposals"][0]["review"]["score"] == out["review"]["overall_score"]

    assert client.patch(f"/history/{jid}/status", json={"status": "applied"}).status_code == 200
    assert client.patch(f"/history/{jid}/status", json={"status": "bogus"}).status_code == 422
    hist = client.get("/history").json()
    assert hist[0]["status"] == "applied" and hist[0]["proposal_count"] == 1

    assert client.delete(f"/history/{jid}").status_code == 200
    assert client.delete(f"/history/{jid}").status_code == 404
    assert client.get("/history").json() == []


def test_standalone_endpoints(client):
    assert client.post("/check-risk", json={"description": SCAM}).json()["level"] == "high"
    assert client.post("/match-skills", json={"description": JOB}).json()["match"]["score"] > 0
    r = client.post("/review-proposal", json={"job_description": JOB, "proposal": "Hello, I can build this in Python."})
    assert r.status_code == 200 and "overall_score" in r.json()
    h = client.get("/health").json()
    assert h["ai_mode"] == "offline-heuristic" and h["ai_order"] == []
    assert {p["name"] for p in h["ai_providers"]} == {"gemini", "groq", "openai"}
    assert client.post("/llm/test").status_code == 422  # no key configured


# ---- CV upload ----
CV = """ALI RAZA
Full Stack Developer
ali.raza@example.com | +92 300 1234567 | https://github.com/aliraza | linkedin.com/in/aliraza

SUMMARY
Developer with 4 years of experience building web apps.

EXPERIENCE
Software Engineer, Acme Soft (2021 - 2025)
- Built REST APIs with Python and FastAPI serving 50k users
- Developed React dashboards and deployed with Docker on AWS

EDUCATION
BS Computer Science, FAST NUCES, 2021

SKILLS
Python, FastAPI, React, PostgreSQL, Docker, Git

PROJECTS
Inventory SaaS - multi-tenant app built with React and FastAPI
"""


def _make_docx(text: str) -> bytes:
    import docx
    d = docx.Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _make_pdf(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for line in text.splitlines():
        c.drawString(40, y, line[:110])
        y -= 14
    c.save()
    return buf.getvalue()


@pytest.mark.parametrize("name,data", [("cv.txt", CV.encode()), ("cv.docx", _make_docx(CV)), ("cv.pdf", _make_pdf(CV))])
def test_cv_parsing_all_formats(name, data):
    r = cv_parser.parse(name, data)
    d = r["draft"]
    assert d["name"] == "Ali Raza"
    assert d["email"] == "ali.raza@example.com"
    assert {"Python", "React", "DevOps", "Git"} <= {s["name"] for s in d["skills"]}
    assert "FAST NUCES" in d["education"]
    assert any("github.com/aliraza" in u for u in d["links"])
    assert r["ai"] is False and "Acme Soft" in r["cv_text"]


def test_cv_rejects_bad_files(client):
    for name, data, hint in [("cv.exe", b"MZ" + b"x" * 200, "Unsupported"), ("cv.pdf", b"not a pdf" * 20, "valid PDF"),
                             ("cv.txt", b"hi", "Could not read"), ("cv.docx", b"", "empty")]:
        r = client.post("/profile/import-cv", files={"file": (name, data)})
        assert r.status_code == 422 and hint in r.json()["detail"], (name, r.json())


def test_cv_import_and_persistence(client):
    r = client.post("/profile/import-cv", files={"file": ("ali.docx", _make_docx(CV))})
    assert r.status_code == 200
    body = r.json()
    prof = {**body["draft"], "cv_text": body["cv_text"], "cv_filename": body["cv_filename"]}
    saved = client.post("/profile", json=prof).json()
    assert saved["cv_filename"] == "ali.docx" and saved["cv_chars"] > 100 and "cv_text" not in saved
    # saving the profile again without cv fields must keep the stored CV
    again = client.post("/profile", json={"name": "Ali Raza", "skills": []}).json()
    assert again["cv_chars"] == saved["cv_chars"]
    assert "Acme Soft" in __import__("db").get_profile()["cv_text"]
    # explicit removal
    gone = client.post("/profile", json={"name": "Ali Raza", "skills": [], "remove_cv": True}).json()
    assert gone["cv_chars"] == 0 and gone["cv_filename"] is None
    client.post("/profile", json=PROFILE)  # restore for later tests


# ---- AI providers (mocked HTTP, no network) ----
def _fake_post(calls, responses):
    def post(url, headers=None, json=None, timeout=None):
        calls.append((url, headers["Authorization"], dict(json)))
        status, body = responses[len(calls) - 1]
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))
    return post


def _ok(text):
    return 200, {"choices": [{"message": {"content": text}}]}


def test_provider_order_and_fallback(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "g-key")
    monkeypatch.setattr(config, "GROQ_API_KEY", "q-key")
    monkeypatch.setattr(config, "LLM_PROVIDERS", ["gemini", "groq"])
    assert [p.name for p in llm.providers()] == ["gemini", "groq"]
    assert llm.status()["mode"] == "llm" and llm.status()["order"] == ["gemini", "groq"]
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)

    # Gemini is rate limited three times -> Groq answers with fenced JSON
    calls = []
    monkeypatch.setattr(llm.httpx, "post", _fake_post(calls, [(429, {})] * 3 + [_ok('```json\n{"a": 1}\n```')]))
    assert llm.complete_json("sys", "user") == {"a": 1}
    assert "generativelanguage.googleapis.com" in calls[0][0] and calls[0][1] == "Bearer g-key"
    assert "api.groq.com" in calls[3][0] and calls[3][1] == "Bearer q-key"
    assert calls[3][2]["model"] == config.GROQ_MODEL and "gpt-oss" in config.GROQ_MODEL

    # a 400 (parameter rejected) retries once without the optional extras
    calls.clear()
    monkeypatch.setattr(llm.httpx, "post", _fake_post(calls, [(400, {}), _ok("hello")]))
    assert llm.complete_text("sys", "user") == "hello"
    assert "reasoning_effort" in calls[0][2] and "reasoning_effort" not in calls[1][2]

    # everything fails -> None, so agents fall back to heuristics
    monkeypatch.setattr(llm.httpx, "post", _fake_post([], [(500, {})] * 20))
    assert llm.complete_text("s", "u") is None and llm.complete_json("s", "u") is None


def test_llm_powers_agents_when_configured(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "q-key")
    monkeypatch.setattr(config, "LLM_PROVIDERS", ["groq"])
    answer = '{"name": "Sara Khan", "headline": "UI Designer", "skills": [{"name": "Figma", "proficiency": "expert"}, ' \
             '{"name": "Figma"}, {"name": "Branding", "proficiency": "wizard"}], "links": ["javascript:alert(1)", "https://x.com/s"]}'
    monkeypatch.setattr(llm.httpx, "post", _fake_post([], [_ok(answer)]))
    r = cv_parser.parse("sara.txt", CV.encode())
    d = r["draft"]
    assert r["ai"] is True and d["name"] == "Sara Khan" and d["headline"] == "UI Designer"
    assert [s["name"] for s in d["skills"]] == ["Figma", "Branding"]
    assert d["skills"][1]["proficiency"] == "intermediate"  # invalid level is normalized
    assert "javascript:alert(1)" not in d["links"] and "https://x.com/s" in d["links"]
    assert d["email"] == "ali.raza@example.com"  # heuristic value kept where the model gave none


# ---- AI skill matching (mocked HTTP) ----
def test_ai_matcher_credits_transferable_experience(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "q-key")
    monkeypatch.setattr(config, "LLM_PROVIDERS", ["groq"])
    seen = []
    answer = ('{"score": 64, "matched": ["Client communication", "Technical literacy"], "weak": ["Ticketing tools"], '
              '"missing": ["US hours"], "explanation": "Running a business shows client work and API experience."}')

    def post(url, headers=None, json=None, timeout=None):
        seen.append(json["messages"][1]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr(llm.httpx, "post", post)

    analysis = {"title": "Client success manager", "required_skills": ["Client-facing communication", "Ticketing"]}
    profile = {**PROFILE, "cv_text": "Founder of Shopping Mela, handled clients and built REST APIs."}
    m = skill_matcher.run(analysis, profile, "Be the point of contact for clients.")
    assert m["score"] == 64 and m["method"] == "ai" and "Client communication" in m["matched"]
    assert "Shopping Mela" in seen[0] and "point of contact" in seen[0]  # CV and posting reach the model
    assert "not a guarantee" in m["explanation"]


def test_ai_matcher_falls_back_to_keywords(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "q-key")
    monkeypatch.setattr(config, "LLM_PROVIDERS", ["groq"])
    bad = {"choices": [{"message": {"content": '{"score": "n/a"}'}}]}
    monkeypatch.setattr(llm.httpx, "post", lambda url, **kw: httpx.Response(200, json=bad, request=httpx.Request("POST", url)))
    m = skill_matcher.run(job_analyzer.run(JOB), PROFILE, JOB)
    assert m["method"] == "keywords" and m["score"] > 0 and "Python" in m["matched"]


def test_matcher_empty_profile_and_cv_only():
    a = job_analyzer.run(JOB)
    assert skill_matcher.run(a, {"name": "X", "skills": []}, JOB)["has_profile"] is False
    # a CV alone (no skill chips) is enough content to attempt a match
    assert skill_matcher.run(a, {"name": "X", "skills": [], "cv_text": "Python developer " * 20}, JOB)["has_profile"] is True
