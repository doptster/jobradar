"""Resume upload/edit, per-job tailoring and apply packs."""

from __future__ import annotations

import contextlib
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse
from jobradar_apply_assist import ApplyAssistant, ApplyPack
from jobradar_llm import LLMError, LLMRefusal
from jobradar_resume import (
    LLMTailor,
    Resume,
    TailorResult,
    apply_suggestions,
    keyword_coverage,
    parse_pdf,
    render_html,
    structure_with_llm,
)
from jobradar_resume.parse import pdf_text
from jobradar_storage import DocumentRepo, JobRepo
from pydantic import BaseModel

from ..deps import ConfigDep, LLMDep, SessionDep

router = APIRouter(tags=["resume & apply"])
MAX_PDF = 5 * 1024 * 1024


class LLMStatus(BaseModel):
    configured: bool
    provider: str
    model: str | None


@router.get("/llm/status", response_model=LLMStatus)
def llm_status(cfg: ConfigDep, llm: LLMDep) -> LLMStatus:
    return LLMStatus(
        configured=llm is not None,
        provider=cfg.llm.provider,
        model=getattr(llm, "model", None) or cfg.llm.model,
    )


def _resume(s: SessionDep) -> Resume:
    data = DocumentRepo(s).latest("resume")
    if data is None:
        raise HTTPException(404, "upload a resume first")
    return Resume.model_validate(data)


@router.post("/resume", response_model=Resume, status_code=201)
async def upload_resume(
    file: UploadFile,
    s: SessionDep,
    llm: LLMDep,
    bg: BackgroundTasks,
    structure: bool = Query(True, description="use the LLM if configured"),
) -> Resume:
    data = await file.read()
    if len(data) > MAX_PDF or not data.startswith(b"%PDF"):
        raise HTTPException(400, "please upload a PDF under 5 MB")
    try:
        resume = parse_pdf(data)
        if structure and llm is not None:
            with contextlib.suppress(LLMError, ValueError):  # keep the heuristic parse
                resume = structure_with_llm(pdf_text(data), llm)
    except Exception as e:
        raise HTTPException(400, f"could not read this PDF: {e}") from e
    DocumentRepo(s).save("resume", resume.model_dump(), impl="resume@0.1.0")
    s.commit()
    bg.add_task(_rescore)  # every job's fit now reflects this resume
    return resume


def _rescore() -> None:
    from .preferences import _rescore as rescore

    rescore()


@router.get("/resume", response_model=Resume)
def get_resume(s: SessionDep) -> Resume:
    return _resume(s)


@router.put("/resume", response_model=Resume)
def edit_resume(body: Resume, s: SessionDep) -> Resume:
    DocumentRepo(s).save("resume", body.model_dump(), impl="manual")
    s.commit()
    return body


@router.get("/resume.html", response_class=HTMLResponse)
def resume_html(s: SessionDep) -> str:
    return render_html(_resume(s))


def _job(s: SessionDep, fp: str) -> Any:
    job = JobRepo(s).get(fp)
    if job is None:
        raise HTTPException(404, "job not found")
    return job


def _skill_vocab() -> list[str]:
    try:
        from jobradar_skill_extractor import SKILLS

        return list(SKILLS)
    except ImportError:  # module not installed: grounding still checks numbers/names
        return []


@router.post("/jobs/{fp}/tailor", response_model=TailorResult)
def tailor(fp: str, s: SessionDep, cfg: ConfigDep, llm: LLMDep) -> TailorResult:
    job, resume = _job(s, fp), _resume(s)
    if llm is None:
        present, missing, cov = keyword_coverage(resume, job)
        res = TailorResult(
            job_fingerprint=fp,
            suggestions=[],
            keywords_present=present,
            keywords_missing=missing,
            coverage=cov,
            impl="keywords-only",
        )
    else:
        try:
            res = LLMTailor(llm, _skill_vocab()).tailor(resume, job, fp)
        except LLMRefusal as e:
            raise HTTPException(422, str(e)) from e
        except (LLMError, ValueError) as e:
            raise HTTPException(502, f"LLM failed: {e}") from e
    DocumentRepo(s).save("tailoring", res.model_dump(), job_fingerprint=fp, impl=res.impl)
    s.commit()
    return res


@router.get("/jobs/{fp}/tailor", response_model=TailorResult)
def get_tailoring(fp: str, s: SessionDep) -> TailorResult:
    data = DocumentRepo(s).latest("tailoring", fp)
    if data is None:
        raise HTTPException(404, "not tailored yet")
    return TailorResult.model_validate(data)


class AcceptIn(BaseModel):
    accepted: list[int]  # indices into the latest tailoring's suggestions


@router.post("/jobs/{fp}/tailor/accept", response_model=Resume)
def accept(fp: str, body: AcceptIn, s: SessionDep) -> Resume:
    data = DocumentRepo(s).latest("tailoring", fp)
    if data is None:
        raise HTTPException(404, "not tailored yet")
    res = TailorResult.model_validate(data)
    chosen = [res.suggestions[i] for i in body.accepted if 0 <= i < len(res.suggestions)]
    tailored = apply_suggestions(_resume(s), chosen)
    DocumentRepo(s).save("tailored_resume", tailored.model_dump(), job_fingerprint=fp)
    s.commit()
    return tailored


@router.get("/jobs/{fp}/resume.html", response_class=HTMLResponse)
def tailored_html(fp: str, s: SessionDep) -> str:
    job = _job(s, fp)
    data = DocumentRepo(s).latest("tailored_resume", fp)
    r = Resume.model_validate(data) if data else _resume(s)
    return render_html(r, title=f"{r.name} - {job.title}, {job.company}")


@router.post("/jobs/{fp}/apply-pack", response_model=ApplyPack)
def apply_pack(fp: str, s: SessionDep, cfg: ConfigDep, llm: LLMDep) -> ApplyPack:
    job = _job(s, fp)
    data = DocumentRepo(s).latest("tailored_resume", fp) or DocumentRepo(s).latest("resume")
    text = Resume.model_validate(data).text if data else ""
    try:
        pack = ApplyAssistant(cfg, llm).build(job, text)
    except LLMRefusal as e:
        raise HTTPException(422, str(e)) from e
    except (LLMError, ValueError) as e:
        raise HTTPException(502, f"LLM failed: {e}") from e
    DocumentRepo(s).save("apply_pack", pack.model_dump(), job_fingerprint=fp, impl=pack.impl)
    s.commit()
    return pack


@router.get("/jobs/{fp}/apply-pack", response_model=ApplyPack)
def get_apply_pack(fp: str, s: SessionDep) -> ApplyPack:
    data = DocumentRepo(s).latest("apply_pack", fp)
    if data is None:
        raise HTTPException(404, "no apply pack yet")
    return ApplyPack.model_validate(data)
