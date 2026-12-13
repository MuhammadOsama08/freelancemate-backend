from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

import config
import db
from agents import cv_parser
from schemas import ProfileIn

router = APIRouter(tags=["profile"])


def _public(p: dict | None) -> dict:
    """Profile for the extension: the full CV text stays on the server, only its size is exposed."""
    if not p:
        return {"name": "", "skills": [], "links": [], "cv_filename": None, "cv_chars": 0}
    out = {k: v for k, v in p.items() if k != "cv_text"}
    out["cv_chars"] = len(p.get("cv_text") or "")
    out["cv_filename"] = p.get("cv_filename") if out["cv_chars"] else None
    return out


@router.post("/profile")
def save_profile(p: ProfileIn):
    data = p.model_dump()
    existing = db.get_profile() or {}
    if data.pop("remove_cv"):
        data["cv_text"], data["cv_filename"] = None, None
    elif data["cv_text"] is None:
        data["cv_text"], data["cv_filename"] = existing.get("cv_text"), existing.get("cv_filename")
    db.save_profile(data)
    return _public(db.get_profile())


@router.get("/profile")
def get_profile():
    # An empty profile is valid on first run.
    return _public(db.get_profile())


@router.post("/profile/import-cv")
async def import_cv(file: UploadFile = File(...)):
    """Reads a PDF/DOCX/TXT CV and returns a profile draft. Nothing is saved until the user presses Save."""
    data = await file.read(config.MAX_CV_BYTES + 1)
    try:
        # PDF parsing and the AI call are blocking, so keep them off the event loop
        return await run_in_threadpool(cv_parser.parse, file.filename or "", data)
    except cv_parser.CVError as e:
        raise HTTPException(422, str(e))
