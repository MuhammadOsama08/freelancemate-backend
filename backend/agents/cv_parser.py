"""CV Parser: reads an uploaded CV (PDF / DOCX / TXT) and turns it into a profile draft.

Nothing is saved here. The extension shows the draft so the freelancer can review and edit it first.
The LLM is asked to use only facts that are in the CV; a rule-based parser is the fallback.
"""
import io
import re

import config
import llm
from agents.skills_vocab import extract_skills

ALLOWED_EXT = (".pdf", ".docx", ".txt", ".md")
LEVELS = {"beginner", "intermediate", "advanced", "expert"}


class CVError(ValueError):
    """Raised with a short, user-readable message."""


# ---------------------------------------------------------------- text extraction
def extract_text(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if not data:
        raise CVError("The file is empty.")
    if len(data) > config.MAX_CV_BYTES:
        raise CVError(f"The file is too large (maximum {config.MAX_CV_BYTES // (1024 * 1024)} MB).")
    if not name.endswith(ALLOWED_EXT):
        raise CVError("Unsupported file type. Please upload a PDF, DOCX or TXT file.")

    if name.endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise CVError("This file does not look like a valid PDF.")
        text = _pdf_text(data)
    elif name.endswith(".docx"):
        if not data.startswith(b"PK"):
            raise CVError("This file does not look like a valid DOCX.")
        text = _docx_text(data)
    else:
        text = data.decode("utf-8", errors="ignore") if data else ""

    text = re.sub(r"[ \t]+\n", "\n", text.replace("\r", "\n").replace("\x00", ""))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 80:
        raise CVError("Could not read any text from this file. If it is a scanned image, "
                      "upload a text-based PDF or DOCX instead.")
    return text[: config.MAX_CV_CHARS]


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:  # noqa: BLE001 - library raises various errors here
                raise CVError("This PDF is password protected. Remove the password and try again.")
        return "\n".join((page.extract_text() or "") for page in reader.pages[:12])
    except CVError:
        raise
    except (PdfReadError, ValueError, OSError, KeyError):
        raise CVError("Could not open this PDF. Try exporting it again or upload a DOCX.")


def _docx_text(data: bytes) -> str:
    import docx

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception:  # noqa: BLE001 - python-docx raises several error types for bad files
        raise CVError("Could not open this DOCX file.")
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            cells = []
            for c in row.cells:
                if c.text.strip() and c.text not in cells:
                    cells.append(c.text.strip())
            parts.append(" | ".join(cells))
    return "\n".join(parts)


# ---------------------------------------------------------------- heuristic parsing
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\],;\"']+|(?:linkedin\.com|github\.com|behance\.net|dribbble\.com|gitlab\.com)/[^\s<>()\[\],;\"']+", re.I)
_HEADINGS = {
    "summary": r"(professional )?(summary|profile|about( me)?|objective|career objective)",
    "experience": r"(work |professional |employment )?(experience|history)|employment|work history",
    "education": r"education|academic(s| background| qualifications)?|qualifications",
    "skills": r"(technical |key |core )?skills|technologies|tech stack|expertise|competenc(y|ies)",
    "projects": r"(selected |personal |key )?projects|portfolio|achievements|accomplishments",
    "other": r"certifications?|courses|languages|interests|hobbies|references|awards|publications|volunteer(ing)?",
}
_HEAD_RE = {k: re.compile(rf"^\s*(?:{v})\s*[:\-–]?\s*$", re.I) for k, v in _HEADINGS.items()}


def _sections(text: str) -> dict[str, str]:
    out: dict[str, list[str]] = {"top": []}
    cur = "top"
    for line in text.splitlines():
        s = line.strip().strip("•·*#").strip()
        key = next((k for k, rx in _HEAD_RE.items() if len(s) <= 40 and rx.match(s)), None)
        if key:
            cur = key
            out.setdefault(cur, [])
            continue
        out.setdefault(cur, []).append(line.rstrip())
    return {k: "\n".join(v).strip() for k, v in out.items()}


def _guess_name(text: str) -> str:
    for line in text.splitlines()[:10]:
        s = line.strip()
        if not s or "@" in s or re.search(r"\d", s) or len(s) > 45:
            continue
        words = s.replace(",", " ").split()
        if 2 <= len(words) <= 4 and all(re.fullmatch(r"[A-Za-z.'’-]+", w) for w in words):
            if s.isupper():
                s = s.title()
            return s
    return ""


def _guess_headline(text: str, name: str) -> str:
    lines = [l.strip() for l in text.splitlines()[:12] if l.strip()]
    for l in lines:
        if l == name or "@" in l or re.search(r"\d{5,}", l) or _URL.search(l) or len(l) > 90:
            continue
        if re.search(r"\b(developer|engineer|designer|writer|editor|analyst|marketer|manager|consultant|"
                     r"specialist|architect|freelancer|programmer|translator|artist|scientist|lead)\b", l, re.I):
            return l[:200]
    return ""


def _skills_from_section(section: str) -> list[str]:
    found = []
    for tok in re.split(r"[,\n;•·|/]+|\s{2,}", section):
        t = re.sub(r"^[\-*•·\s]+|\s+$", "", tok)
        t = re.sub(r"^[A-Za-z &/]{3,25}:\s*", "", t)  # drop "Languages:" style labels
        if 1 < len(t) <= 40 and not re.search(r"[.!?]$", t):
            found.append(t)
    return found


def _heuristic(text: str) -> dict:
    sec = _sections(text)
    name = _guess_name(text)
    em = _EMAIL.search(text)
    email = em.group(0) if em else None
    links = []
    for m in _URL.findall(text):
        m = m.rstrip(".")
        if not m.lower().startswith("http"):
            m = "https://" + m
        if m not in links and "@" not in m:
            links.append(m)

    skills, seen = [], set()
    for s in extract_skills(text) + _skills_from_section(sec.get("skills", ""))[:25]:
        if s.lower() not in seen:
            seen.add(s.lower())
            skills.append({"name": s, "proficiency": "intermediate"})

    exp = sec.get("experience") or sec.get("summary") or ""
    return {
        "name": name,
        "email": email,
        "headline": _guess_headline(text, name),
        "skills": skills[:40],
        "experience": re.sub(r"\n{2,}", "\n", exp)[:3500],
        "education": sec.get("education", "")[:1800],
        "portfolio": sec.get("projects", "")[:3500],
        "links": links[:15],
    }


# ---------------------------------------------------------------- LLM parsing
SYSTEM = (
    "You extract a freelancer profile from a CV. Use ONLY facts that appear in the CV; never invent or "
    "embellish. Return JSON with keys: name (string), email (string or null), headline (one line, e.g. "
    "'Full-stack developer', max 100 chars), skills (list of {name, proficiency}) where proficiency is one of "
    "beginner|intermediate|advanced|expert judged from years used, seniority and projects (default "
    "intermediate), experience (a clean 4-8 line summary of real work history: roles, employers, years, key "
    "achievements with numbers if present), education (short), portfolio (notable projects, 1 line each), "
    "links (list of URLs found in the CV). Use null or empty values when not present. Keep the CV's language."
)


def _clean(d: dict, base: dict) -> dict:
    """Validate LLM output against the profile limits and merge it over the heuristic draft."""
    out = dict(base)

    def s(key: str, limit: int) -> None:
        v = d.get(key)
        if isinstance(v, list):
            v = "\n".join(str(x) for x in v)
        if isinstance(v, str) and v.strip():
            out[key] = v.strip()[:limit]

    s("name", 100); s("email", 200); s("headline", 200)
    s("experience", 4000); s("education", 2000); s("portfolio", 4000)

    sk = d.get("skills")
    if isinstance(sk, list) and sk:
        cleaned, seen = [], set()
        for item in sk:
            nm = item.get("name") if isinstance(item, dict) else item
            lvl = item.get("proficiency") if isinstance(item, dict) else None
            if not isinstance(nm, str) or not nm.strip() or nm.strip().lower() in seen:
                continue
            seen.add(nm.strip().lower())
            lvl = str(lvl).lower() if lvl else "intermediate"
            cleaned.append({"name": nm.strip()[:60], "proficiency": lvl if lvl in LEVELS else "intermediate"})
        if cleaned:
            out["skills"] = cleaned[:50]

    lk = d.get("links")
    if isinstance(lk, list):
        urls = [u.strip() for u in lk if isinstance(u, str) and u.strip().lower().startswith(("http://", "https://"))]
        merged = list(dict.fromkeys(urls + base.get("links", [])))
        out["links"] = merged[:15]
    if out.get("email") and not _EMAIL.fullmatch(out["email"]):
        out["email"] = base.get("email")
    return out


def parse(filename: str, data: bytes) -> dict:
    text = extract_text(filename, data)
    draft = _heuristic(text)
    ai = False
    got = llm.complete_json(SYSTEM, f"CV text:\n\"\"\"\n{text[:14000]}\n\"\"\"")
    if got:
        draft = _clean(got, draft)
        ai = True
    return {"draft": draft, "cv_text": text, "cv_filename": (filename or "cv")[:200], "ai": ai}
