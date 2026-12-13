from fastapi import APIRouter, HTTPException

import db
from schemas import StatusIn

router = APIRouter(tags=["history"])


@router.get("/history")
def history():
    return db.list_history()


@router.get("/history/{job_id}")
def history_item(job_id: int):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "Record not found.")
    return job


@router.patch("/history/{job_id}/status")
def update_status(job_id: int, body: StatusIn):
    if not db.set_status(job_id, body.status):
        raise HTTPException(404, "Record not found.")
    return {"id": job_id, "status": body.status}


@router.delete("/history/{job_id}")
def delete(job_id: int):
    if not db.delete_job(job_id):
        raise HTTPException(404, "Record not found.")
    return {"deleted": job_id}
