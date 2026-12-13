# FreelanceMate AI  (v2)

Chrome extension (Manifest V3, side panel) + FastAPI backend that analyzes freelance jobs, matches your skills,
writes and scores proposals, flags suspicious postings, and keeps a history. Orchestrated with LangGraph, stored in SQLite.

**What's new in v2**
- **Gemini and Groq** support, with automatic fallback between them (plus any OpenAI-compatible API).
- **CV upload** (PDF, DOCX, TXT): your profile is filled automatically and the CV is used as the source of truth for proposals.
- **Premium "Ivory & Midnight" UI** in a side panel (the file picker no longer closes the UI), score rings, history stats, light/dark theme.
- Better proposal prompts (hook, proof, plan, questions, CTA), a new "Confident" tone, parallel LangGraph branches for faster analysis.

## 1. Run the backend
```bash
cd backend
pip install -r requirements.txt
cp .env.example .env          # then add your key(s), see below
uvicorn main:app --reload --port 8000
```
Interactive API docs: http://localhost:8000/docs

### Add Gemini and/or Groq
Edit `backend/.env`:
```
GEMINI_API_KEY=...     # free key: https://aistudio.google.com/apikey
GROQ_API_KEY=...       # free key: https://console.groq.com/keys
LLM_PROVIDERS=gemini,groq,openai   # order = priority; the next one is used if one fails or is rate limited
```
Defaults: `GEMINI_MODEL=gemini-3.8-flash`, `GROQ_MODEL=openai/gpt-oss-120b`. Both are plain env settings, so change them if a
model is renamed or retired (Groq already retired `llama-3.3-70b-versatile`). Restart the backend, then open
**Settings → Test AI connection** in the extension to see which key works.
Without any key the backend runs in **offline heuristic mode**: everything still works with rule-based agents.

## 2. Load the extension
1. Open `chrome://extensions`, enable **Developer mode**.
2. **Load unpacked** and choose the `extension/` folder (Chrome 114+).
3. Click the extension icon: the side panel opens.
4. **Profile → drop your CV**. Review the filled fields and press **Save profile**.
5. **Job** tab: paste a posting or press **Extract from page**, then **Analyze job**, then **Write proposal**.

Right-click selected text on any page for "Analyze selection with FreelanceMate".
If "Extract from page" asks for permission on a site, that is Chrome asking once for that site only.

## Tests
```bash
cd backend && python -m pytest -q tests
```
Covers the agents, API, LangGraph flow, CV parsing for PDF/DOCX/TXT, CV persistence, and the Gemini/Groq fallback (mocked HTTP).

## Privacy notes
- API keys live only in `backend/.env`; they are never stored in the extension.
- CV text is stored in your local SQLite database and is sent to the AI provider(s) you configured when reading the CV and writing proposals.
- The extension never submits applications for you.

## SRS coverage
| SRS | Where |
|---|---|
| FR-01 profile | `routers/profile.py`, Profile tab, CV import `agents/cv_parser.py` |
| FR-02 input | paste, "Extract from page" (`extension/extractor.js`, user-triggered, Upwork/Fiverr/Freelancer/PeoplePerHour/Guru selectors + generic fallback), review before analysis |
| FR-03 analysis | `agents/job_analyzer.py` |
| FR-04 matching | `agents/skill_matcher.py` (deterministic, explainable score) |
| FR-05 proposals | `agents/proposal_writer.py` (profile + CV facts only, editable, regenerate, copy) |
| FR-06 evaluation | `agents/proposal_reviewer.py` (5 criteria + overall + suggestions) |
| FR-07 risk | `agents/risk_checker.py` (reasons + "not a definitive determination" disclaimer) |
| FR-08 questions | `agents/question_generator.py` |
| FR-09 history | `routers/history.py` (list, view, update status, delete) + stats in the History tab |
| FR-10 LangGraph | `graph.py`: analyze → (risk, match, questions in parallel) → gate → [write → review] |
| NFR-03 security | keys backend-only; UI renders untrusted text via DOM text nodes; CORS configurable |
| NFR-04 reliability | input validation, readable errors, provider fallback, offline heuristics |

Extra endpoints: `GET /health` (AI status), `POST /llm/test`, `POST /profile/import-cv`, `GET /history/{id}`, `PATCH /history/{id}/status`.

## Before deploying
- Set `CORS_ORIGINS=chrome-extension://<your-extension-id>` and serve the backend over HTTPS; add that origin to `host_permissions` in `manifest.json`.
- The backend has no user authentication (single local user). Add auth before exposing it publicly.
- Site selectors for job pages need maintenance as those sites change.
