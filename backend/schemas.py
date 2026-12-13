from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

import config


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    proficiency: Literal["beginner", "intermediate", "advanced", "expert"] = "intermediate"


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: Optional[str] = Field(default=None, max_length=200)
    headline: Optional[str] = Field(default=None, max_length=200)
    experience: Optional[str] = Field(default=None, max_length=4000)
    education: Optional[str] = Field(default=None, max_length=2000)
    portfolio: Optional[str] = Field(default=None, max_length=4000)
    links: list[str] = Field(default_factory=list, max_length=20)
    skills: list[SkillIn] = Field(default_factory=list, max_length=100)
    # CV text comes from POST /profile/import-cv. None = keep what is stored; remove_cv=True deletes it.
    cv_text: Optional[str] = Field(default=None, max_length=config.MAX_CV_CHARS)
    cv_filename: Optional[str] = Field(default=None, max_length=200)
    remove_cv: bool = False


class JobIn(BaseModel):
    description: str
    title: Optional[str] = None
    source_url: Optional[str] = None

    @field_validator("description")
    @classmethod
    def _check(cls, v: str) -> str:
        v = v.strip()
        if len(v) < config.MIN_JOB_CHARS:
            raise ValueError(f"Job description is too short (minimum {config.MIN_JOB_CHARS} characters).")
        if len(v) > config.MAX_JOB_CHARS:
            raise ValueError(f"Job description is too long (maximum {config.MAX_JOB_CHARS} characters).")
        if len(set(v.lower())) < 8:
            raise ValueError("This does not look like a valid job description.")
        return v


class MatchIn(JobIn):
    pass


class GenerateIn(JobIn):
    job_id: Optional[int] = None
    tone: Literal["professional", "friendly", "concise", "confident"] = "professional"
    instructions: Optional[str] = Field(default=None, max_length=1000)
    skip_review: bool = False


class ReviewIn(BaseModel):
    job_description: str = Field(min_length=config.MIN_JOB_CHARS, max_length=config.MAX_JOB_CHARS)
    proposal: str = Field(min_length=20, max_length=10000)
    proposal_id: Optional[int] = None


class StatusIn(BaseModel):
    status: Literal["saved", "applied", "interview", "won", "rejected", "ignored"]
