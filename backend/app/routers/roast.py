"""
Roast router — handles resume upload, text extraction, deduplication, AI analysis, and retrieval.
"""


import hashlib
import logging
import os
import re
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app.core.limiter import limiter
from app.db import database
from app.i18n.mapping import DEFAULT_LANGUAGE, language_from_request
from app.services import ai_analyzer, extractor, interview_griller
from app.services.ai_analyzer import analyze_resume
from app.services.bullet_rewriter import rewrite_bullet
from app.services.carousel_service import generate_linkedin_carousel_pdf
from app.services.certificate_service import generate_certificate_pdf, get_credential_title
from app.services.pro_auth import get_authenticated_pro_email
from app.services.resume_validator import validate_is_resume

logger = logging.getLogger("roast")

SAMPLE_ROAST_RESPONSE = {
    "id": "demo",
    "overall_score": 28,
    "band": "weak",
    "one_line_verdict": "Bhai resume hai ya suspense novel? 🕵️",
    "experience_header_line": "TechCorp Labs — Software Engineer (2022–Present)",
    "issues": [
        {
            "quoted_text": "Responsible for building reusable UI components and collaborating across teams",
            "category": "no-metrics",
            "badge_label": "PROOF DE DO",
            "roast": "\"Responsible for\" likhna band karo yaar 😩 recruiter ko number chahiye, kahani nahi.",
            "fix": "Kuch is tarah likho: 'Built 12 reusable UI components, cutting page load time by 30%' — number daalo, impact dikhao.",
            "start_offset": 45,
            "end_offset": 125,
            "severity_rank": 1,
        },
        {
            "quoted_text": "Leveraged synergistic paradigms to accelerate core business outcomes",
            "category": "buzzword",
            "badge_label": "BUZZWORD OVERDOSE",
            "roast": "Ye word har second resume mein hai bhai, tu unique kaise banega isse?",
            "fix": "Corporate jargon cut karo aur seedha bolo: 'Led checkout redesign, reducing cart drop-off by 18%'.",
            "start_offset": 130,
            "end_offset": 200,
            "severity_rank": 2,
        },
        {
            "quoted_text": "DECLARATION: I hereby declare that all information is true to my knowledge",
            "category": "formatting",
            "badge_label": "FORMAT BIGDA HUA",
            "roast": "Bhai 2005 ka declaration kyu daal rakha hai? ✋ Modern tech resume mein iski zaroorat nahi hai.",
            "fix": "Declaration section poora delete kardo aur whitespace ko project links ke liye use karo.",
            "start_offset": 210,
            "end_offset": 285,
            "severity_rank": 3,
        },
        {
            "quoted_text": "Hobbies: Playing cricket, watching movies, listening to music",
            "category": "irrelevant",
            "badge_label": "YE KYUN LIKHA BHAI",
            "roast": "Ye yahan kyun hai bhai? Iska job se koi lena dena nahi 🤔",
            "fix": "Hobbies section hatao aur wahan hackathon rank ya open-source contributions mention karo.",
            "start_offset": 290,
            "end_offset": 350,
            "severity_rank": 4,
        },
        {
            "quoted_text": "Curriculum Vitae (Page 1 of 4) — Detailed Experience",
            "category": "length",
            "badge_label": "ITNA LAMBA KYUN",
            "roast": "Recruiter 6 second dekhta hai resume, tune usse 4 page bana diya.",
            "fix": "Isko 1 page mein fit karo. Purani schooling aur obvious baatein hatao.",
            "start_offset": 355,
            "end_offset": 405,
            "severity_rank": 5,
        },
        {
            "quoted_text": "SKILS: Pythno, Jacascript, C++",
            "category": "typo",
            "badge_label": "SPELLING MISS HAI",
            "roast": "Spelling mistake hai bhai, spellcheck bhi nahi chalaya kya? 😩",
            "fix": "Typo fix karo: 'Python, JavaScript, C++' — submission se pehle ek baar Grammarly zaroor run karo.",
            "start_offset": 410,
            "end_offset": 440,
            "severity_rank": 6,
        },
    ],
    "total_issues": 6,
    "strengths": [
        "Tech stack modern hai — FastAPI aur React achha combination hai 🚀",
        "Projects section mein GitHub links live hain 🔥",
    ],
    "is_truncated": False,
    "created_at": "2026-09-01T12:00:00Z",
}

ENGLISH_SAMPLE_ROAST_RESPONSE = {
    "id": "demo",
    "overall_score": 28,
    "band": "weak",
    "one_line_verdict": "Is this a resume or a mystery novel? Let's see some evidence 🕵️",
    "experience_header_line": "TechCorp Labs — Software Engineer (2022–Present)",
    "issues": [
        {
            "quoted_text": "Responsible for building reusable UI components and collaborating across teams",
            "category": "no-metrics",
            "badge_label": "WHERE IS PROOF",
            "roast": "This line has a verb and a shrug. Zero numbers and the recruiter keeps scrolling 📉",
            "fix": "Quantify this: 'Built 12 reusable UI components in React/TS, reducing average page load time by 30%'.",
            "start_offset": 45,
            "end_offset": 125,
            "severity_rank": 1,
        },
        {
            "quoted_text": "Leveraged synergistic paradigms to accelerate core business outcomes",
            "category": "buzzword",
            "badge_label": "BUZZWORD OVERLOAD",
            "roast": "Every resume on earth says this. Recruiters stopped reading it as information around 2015 🤖",
            "fix": "Cut the corporate jargon and write: 'Led checkout redesign, reducing cart abandonment rate by 18%'.",
            "start_offset": 130,
            "end_offset": 200,
            "severity_rank": 2,
        },
        {
            "quoted_text": "DECLARATION: I hereby declare that all information is true to my knowledge",
            "category": "formatting",
            "badge_label": "FORMATTING CHAOS",
            "roast": "Declarations and signatures retired in 2005. Don't spend premium whitespace on legal disclaimers ✋",
            "fix": "Delete the entire declaration section and use the space for live portfolio or GitHub project links.",
            "start_offset": 210,
            "end_offset": 285,
            "severity_rank": 3,
        },
        {
            "quoted_text": "Hobbies: Playing cricket, watching movies, listening to music",
            "category": "irrelevant",
            "badge_label": "OUT OF PLACE",
            "roast": "Was this detail required, or did it just wander in? A recruiter does not need to know this 🤔",
            "fix": "Remove hobbies and highlight hackathon achievements, certifications, or open-source PRs.",
            "start_offset": 290,
            "end_offset": 350,
            "severity_rank": 4,
        },
        {
            "quoted_text": "Curriculum Vitae (Page 1 of 4) — Detailed Experience",
            "category": "length",
            "badge_label": "TRIM THE FAT",
            "roast": "Recruiters give this six seconds. You gave them a four-page novella 📚",
            "fix": "Condense to a single sharp page. Remove outdated schooling and obvious generic job duties.",
            "start_offset": 355,
            "end_offset": 405,
            "severity_rank": 5,
        },
        {
            "quoted_text": "SKILS: Pythno, Jacascript, C++",
            "category": "typo",
            "badge_label": "SPELLCHECK FAILED",
            "roast": "One typo and 'detail-oriented' becomes a joke at your expense 😩",
            "fix": "Correct spelling: 'Python, JavaScript, C++' — run spellcheck before submitting any application.",
            "start_offset": 410,
            "end_offset": 440,
            "severity_rank": 6,
        },
    ],
    "total_issues": 6,
    "strengths": [
        "Modern tech stack highlighted — FastAPI and React are an attractive combination 🚀",
        "Direct GitHub links included under key project entries 🔥",
    ],
    "is_truncated": False,
    "created_at": "2026-09-01T12:00:00Z",
}

router = APIRouter(prefix="/api", tags=["roast"])

MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB
FREE_TIER_LIMIT = int(os.getenv("FREE_TIER_DAILY_LIMIT", "1"))
IP_SHARED_LIMIT = int(os.getenv("IP_SHARED_DAILY_LIMIT", "10"))


def _device_fingerprint(request: Request) -> str:
    """
    Generate a semi-stable anonymous fingerprint from IP + User-Agent.
    Binds client IP, User-Agent, and any custom ID to prevent header rotation bypass.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "127.0.0.1")
    ua = request.headers.get("User-Agent", "standard-browser")
    custom_fp = (request.headers.get("X-Device-Fingerprint") or "").strip()
    raw = f"{ip}:{ua}:{custom_fp}" if custom_fp else f"{ip}:{ua}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


@router.post("/roast")
@limiter.limit("10/minute")
async def create_roast(
    request: Request,
    file: UploadFile = File(...),
    persona: Optional[str] = Form("default"),
) -> JSONResponse:
    raw_name = os.path.basename(file.filename or "resume.pdf")
    filename = re.sub(r"[^\w\.\-]", "_", raw_name)[:120] or "resume.pdf"
    content_type = file.content_type or ""

    # 1. Read bytes & validate size
    try:
        file_bytes = await file.read()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="File upload was interrupted. Please check your connection and upload again.",
        )

    if len(file_bytes) == 0:
        raise HTTPException(
            status_code=422,
            detail="That file is empty (0 bytes). Please upload a complete resume document.",
        )

    if len(file_bytes) > MAX_FILE_SIZE:
        size_mb = f"{len(file_bytes) / 1024 / 1024:.1f}"
        raise HTTPException(
            status_code=413,
            detail=f"File too large ({size_mb}MB). Maximum supported size is 5MB.",
        )

    # 2. Rate-limit & Pro subscription check (server-enforced)
    forwarded = request.headers.get("X-Forwarded-For")
    client_ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "127.0.0.1")
    ip_key = f"ip:{client_ip}"

    auth_pro_email = get_authenticated_pro_email(request)
    is_pro = False
    if auth_pro_email:
        clean_email = auth_pro_email.strip().lower()
        sub_status = database.get_user_subscription(clean_email)
        if sub_status == "pro":
            is_pro = True
    elif request.headers.get("X-User-Email") or request.query_params.get("email"):
        unauth_email = (request.headers.get("X-User-Email") or request.query_params.get("email") or "").strip().lower()
        if database.get_user_subscription(unauth_email) == "pro":
            logger.warning(f"Unauthenticated Pro claim blocked for {unauth_email}: Missing cryptographic Pro token.")

    is_free_tier = not is_pro
    fingerprint = _device_fingerprint(request)
    fp_usage = database.get_usage_count(fingerprint)
    ip_usage = database.get_usage_count(ip_key)
    user_email = (
        auth_pro_email
        or (request.headers.get("X-User-Email") or "").strip().lower()
        or (request.query_params.get("email") or "").strip().lower()
        or None
    )
    email_usage = database.get_usage_count(f"email:{user_email}") if user_email and is_free_tier else 0

    # Section 0C: Per-device fingerprint limit (1/day) protects individual quotas,
    # while shared-IP limit (IP_SHARED_LIMIT, default 10/day) prevents header rotation abuse
    # without blocking normal shared CGNAT or hostel/office networks.
    if is_free_tier and (fp_usage >= FREE_TIER_LIMIT or ip_usage >= IP_SHARED_LIMIT or email_usage >= FREE_TIER_LIMIT):
        limit_msg = (
            f"You have used your {FREE_TIER_LIMIT} free roast for today. Upgrade to Pro for unlimited daily roasts."
            if (fp_usage >= FREE_TIER_LIMIT or email_usage >= FREE_TIER_LIMIT)
            else f"Daily free limit reached for this network ({IP_SHARED_LIMIT} free roasts). Upgrade to Pro for unlimited daily roasts."
        )
        raise HTTPException(
            status_code=429,
            detail={
                "error": "daily_limit_reached",
                "message": limit_msg,
                "upgrade_url": "/pricing",
            },
        )

    # 3. Deduplication check (avoid double processing on rapid double-clicks from the same user/device)
    lang = language_from_request(request)
    safe_persona = (persona or "default").strip().lower()
    if safe_persona not in ("default", "faang_staff", "yc_founder", "desi_hr"):
        safe_persona = "default"
    content_hash = hashlib.sha256(
        file_bytes + b":" + fingerprint.encode() + b":" + lang.encode() + b":" + safe_persona.encode()
    ).hexdigest()
    existing_roast_id = database.check_dedup(content_hash)
    if existing_roast_id:
        existing_roast = database.get_roast(existing_roast_id)
        if existing_roast and "overall_score" in existing_roast:
            import json as _json
            issues = existing_roast.get("issues") or []
            if isinstance(issues, str):
                try:
                    issues = _json.loads(issues)
                except Exception:
                    issues = []
            strengths = existing_roast.get("strengths") or []
            if isinstance(strengths, str):
                try:
                    strengths = _json.loads(strengths)
                except Exception:
                    strengths = []

            issues = issues or []
            strengths = strengths or []

            return JSONResponse(
                content={
                    "id": existing_roast_id,
                    "overall_score": existing_roast["overall_score"],
                    "band": existing_roast.get("band", "mid"),
                    "one_line_verdict": existing_roast.get("one_line_verdict", ""),
                    "experience_header_line": existing_roast.get("experience_header_line"),
                    "issues": issues[:3] if is_free_tier else issues,
                    "total_issues": len(issues),
                    "strengths": strengths,
                    "is_truncated": is_free_tier and len(issues) > 3,
                    "was_document_truncated": existing_roast.get("was_document_truncated", False),
                }
            )

    # 4. Extract text & validate magic bytes
    try:
        resume_text, was_truncated = extractor.extract_text(filename, content_type, file_bytes)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="Failed to read your document. Try exporting it fresh as a PDF or standard DOCX.",
        )

    # 4b. Validate document is a genuine resume/CV (reject random subject PDFs, exam papers, syllabus, invoices)
    is_resume, resume_err = validate_is_resume(resume_text, filename=filename, lang=lang)
    if not is_resume:
        raise HTTPException(status_code=422, detail=resume_err)

    # 5. AI analysis
    try:
        analysis = analyze_resume(resume_text, language=lang, persona=safe_persona)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="Our AI grader encountered an unexpected error. Please try again in a few moments.",
        )

    # 6. Increment usage counters (only for free tier users)
    if is_free_tier:
        database.increment_usage(fingerprint)
        database.increment_usage(ip_key)
        if user_email:
            database.increment_usage(f"email:{user_email}")

    # 7. Store result
    roast_id = database.save_roast(
        overall_score=analysis["overall_score"],
        band=analysis["band"],
        one_line_verdict=analysis["one_line_verdict"],
        issues=analysis["issues"],
        strengths=analysis["strengths"],
        device_fingerprint=fingerprint,
        resume_text=resume_text,
        experience_header_line=analysis.get("experience_header_line"),
    )

    # Register in dedup cache
    database.register_dedup(content_hash, roast_id)

    # 8. Build response
    all_issues = analysis["issues"]
    is_truncated = is_free_tier and len(all_issues) > 3
    visible_issues = all_issues[:3] if is_free_tier else all_issues

    return JSONResponse(
        content={
            "id": roast_id,
            "overall_score": analysis["overall_score"],
            "band": analysis["band"],
            "one_line_verdict": analysis["one_line_verdict"],
            "experience_header_line": analysis.get("experience_header_line"),
            "issues": visible_issues,
            "total_issues": len(all_issues),
            "strengths": analysis["strengths"],
            "is_truncated": is_truncated,
            "was_document_truncated": was_truncated,
            "persona": safe_persona,
        }
    )


@router.get("/roast/demo")
async def get_demo_roast(request: Request) -> JSONResponse:
    lang = language_from_request(request)
    demo_data = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
    return JSONResponse(content=demo_data)


@router.get("/roast/{roast_id}")
async def get_roast(roast_id: str, request: Request, email: Optional[str] = None) -> JSONResponse:
    # Check if request comes with cryptographically verified Pro token
    auth_pro_email = get_authenticated_pro_email(request)
    is_pro = False
    if auth_pro_email:
        clean_email = auth_pro_email.strip().lower()
        is_pro = (database.get_user_subscription(clean_email) == "pro")
    elif email or request.headers.get("X-User-Email"):
        unauth_email = (email or request.headers.get("X-User-Email") or "").strip().lower()
        if database.get_user_subscription(unauth_email) == "pro":
            logger.warning(f"Unauthenticated Pro claim on GET /roast blocked for {unauth_email}")

    if roast_id in ("demo", "demo-roast", "sample-roast-1"):
        lang = language_from_request(request)
        demo_source = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
        demo_resp = dict(demo_source)
        if is_pro:
            demo_resp["is_truncated"] = False
        return JSONResponse(content=demo_resp)

    row = database.get_roast(roast_id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="This roast is not found or has expired (anonymous roasts are purged after 7 days).",
        )

    import json as _json
    issues = row.get("issues", [])
    if isinstance(issues, str):
        try:
            issues = _json.loads(issues)
        except Exception:
            issues = []

    strengths = row.get("strengths", [])
    if isinstance(strengths, str):
        try:
            strengths = _json.loads(strengths)
        except Exception:
            strengths = []

    issues = issues or []
    strengths = strengths or []

    is_truncated = (len(issues) > 3) and (not is_pro)
    visible_issues = issues if is_pro else issues[:3]

    return JSONResponse(
        content={
            "id": str(row["id"]),
            "overall_score": row["overall_score"],
            "band": row["band"],
            "one_line_verdict": row["one_line_verdict"],
            "experience_header_line": row.get("experience_header_line"),
            "issues": visible_issues,
            "total_issues": len(issues),
            "strengths": strengths,
            "is_truncated": is_truncated,
            "was_document_truncated": row.get("was_document_truncated", False),
            "created_at": str(row.get("created_at", "")),
        }
    )


@router.get("/roast/{roast_id}/certificate")
@router.get("/certificate/{roast_id}")
async def get_certificate_info(roast_id: str, request: Request) -> JSONResponse:
    lang = language_from_request(request)
    if roast_id in ("demo", "demo-roast", "sample-roast-1"):
        row = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
    else:
        row = database.get_roast(roast_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Roast not found or expired.")
        import json as _json
        row = dict(row)
        if isinstance(row.get("issues"), str):
            try:
                row["issues"] = _json.loads(row["issues"])
            except Exception:
                row["issues"] = []
        if isinstance(row.get("strengths"), str):
            try:
                row["strengths"] = _json.loads(row["strengths"])
            except Exception:
                row["strengths"] = []

    score = row["overall_score"]
    band = row["band"]
    verdict = row["one_line_verdict"]
    title = get_credential_title(score, band, seed=roast_id)

    pdf_path = generate_certificate_pdf(
        roast_id=roast_id,
        candidate_name="Candidate",
        score=score,
        band=band,
        one_line_verdict=verdict,
        created_at=str(row.get("created_at", "")),
        language=lang,
    )

    return JSONResponse(
        content={
            "status": "success",
            "roast_id": roast_id,
            "credential_title": title,
            "download_url": f"/api/roast/{roast_id}/certificate/download",
        }
    )


@router.get("/roast/{roast_id}/certificate/download")
@router.get("/certificate/{roast_id}/download")
async def download_certificate(roast_id: str, request: Request) -> FileResponse:
    lang = language_from_request(request)
    if roast_id in ("demo", "demo-roast", "sample-roast-1"):
        row = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
    else:
        row = database.get_roast(roast_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Roast not found or expired.")
        import json as _json
        row = dict(row)
        if isinstance(row.get("issues"), str):
            try:
                row["issues"] = _json.loads(row["issues"])
            except Exception:
                row["issues"] = []
        if isinstance(row.get("strengths"), str):
            try:
                row["strengths"] = _json.loads(row["strengths"])
            except Exception:
                row["strengths"] = []

    pdf_path = generate_certificate_pdf(
        roast_id=roast_id,
        candidate_name="Candidate",
        score=row["overall_score"],
        band=row["band"],
        one_line_verdict=row["one_line_verdict"],
        created_at=str(row.get("created_at", "")),
        language=lang,
    )

    if not os.path.exists(pdf_path):
        raise HTTPException(status_code=500, detail="Failed to render certificate PDF.")

    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=f"ResumeRoast-Certificate-{roast_id[:8]}.pdf",
        headers={"Content-Disposition": f'attachment; filename="ResumeRoast-Certificate-{roast_id[:8]}.pdf"'},
    )


@router.get("/roast/{roast_id}/carousel")
@router.get("/carousel/{roast_id}")
async def get_carousel_info(roast_id: str, request: Request) -> JSONResponse:
    lang = language_from_request(request)
    if roast_id in ("demo", "demo-roast", "sample-roast-1"):
        row = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
    else:
        row = database.get_roast(roast_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Roast not found or expired.")
        import json as _json
        row = dict(row)
        if isinstance(row.get("issues"), str):
            try:
                row["issues"] = _json.loads(row["issues"])
            except Exception:
                row["issues"] = []
        if isinstance(row.get("strengths"), str):
            try:
                row["strengths"] = _json.loads(row["strengths"])
            except Exception:
                row["strengths"] = []

    return JSONResponse(
        content={
            "status": "success",
            "roast_id": roast_id,
            "title": "LinkedIn 3-Slide Roast Carousel",
            "download_url": f"/api/roast/{roast_id}/carousel/download",
        }
    )


@router.get("/roast/{roast_id}/carousel/download")
@router.get("/carousel/{roast_id}/download")
async def download_carousel(roast_id: str, request: Request) -> FileResponse:
    lang = language_from_request(request)
    if roast_id in ("demo", "demo-roast", "sample-roast-1"):
        row = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
    else:
        row = database.get_roast(roast_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Roast not found or expired.")
        import json as _json
        row = dict(row)
        if isinstance(row.get("issues"), str):
            try:
                row["issues"] = _json.loads(row["issues"])
            except Exception:
                row["issues"] = []
        if isinstance(row.get("strengths"), str):
            try:
                row["strengths"] = _json.loads(row["strengths"])
            except Exception:
                row["strengths"] = []

    pdf_path = generate_linkedin_carousel_pdf(
        roast_id=roast_id,
        roast_data=row,
        app_url=str(request.base_url).rstrip("/"),
    )

    if not os.path.exists(pdf_path):
        raise HTTPException(status_code=500, detail="Failed to render LinkedIn carousel PDF.")

    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=f"ResumeRoast-LinkedIn-Carousel-{roast_id[:8]}.pdf",
        headers={"Content-Disposition": f'attachment; filename="ResumeRoast-LinkedIn-Carousel-{roast_id[:8]}.pdf"'},
    )


class BulletRewriteRequest(BaseModel):
    bullet: str
    target_role: Optional[str] = None
    language: Optional[str] = "en"


@router.post("/rewrite-bullet")
@router.post("/roast/rewrite-bullet")
@limiter.limit("30/minute")
async def rewrite_resume_bullet_endpoint(payload: BulletRewriteRequest, request: Request) -> JSONResponse:
    bullet_text = payload.bullet.strip()
    if not bullet_text:
        raise HTTPException(status_code=422, detail="Bullet text cannot be empty.")
    if len(bullet_text) > 1000:
        raise HTTPException(status_code=422, detail="Bullet text exceeds 1,000 character limit.")

    result = await rewrite_bullet(
        bullet=bullet_text,
        target_role=payload.target_role,
        language=payload.language or "en",
    )
    return JSONResponse(content={"ok": True, "data": result.model_dump()})


class ReactionPayload(BaseModel):
    emoji: str


@router.get("/roast/{roast_id}/reactions")
async def get_reactions(roast_id: str) -> JSONResponse:
    reactions = database.get_roast_reactions(roast_id)
    return JSONResponse(content={"roast_id": roast_id, "reactions": reactions})


_REACTION_COUNTS_BY_CLIENT: dict[str, int] = {}
MAX_REACTIONS_PER_CLIENT_PER_ROAST = 10


@router.post("/roast/{roast_id}/react")
async def add_reaction(roast_id: str, payload: ReactionPayload, request: Request) -> JSONResponse:
    client_key = f"{_device_fingerprint(request)}:{roast_id}"
    if len(_REACTION_COUNTS_BY_CLIENT) > 5000:
        _REACTION_COUNTS_BY_CLIENT.clear()
    current_count = _REACTION_COUNTS_BY_CLIENT.get(client_key, 0)
    if current_count >= MAX_REACTIONS_PER_CLIENT_PER_ROAST:
        # Rate-limit reached; return existing reactions without incrementing
        reactions = database.get_roast_reactions(roast_id)
        return JSONResponse(content={"roast_id": roast_id, "reactions": reactions, "limited": True})

    raw_emoji = payload.emoji.strip()
    unicode_map = {
        "😂": "laugh",
        "🤣": "laugh",
        "🔥": "fire",
        "💀": "skull",
        "☠️": "skull",
        "☠": "skull",
        "👀": "eyes",
    }
    emoji = unicode_map.get(raw_emoji, raw_emoji.lower())
    if emoji not in database.VALID_REACTION_EMOJIS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid emoji. Must be one of: {sorted(list(database.VALID_REACTION_EMOJIS))} or matching symbols",
        )
    _REACTION_COUNTS_BY_CLIENT[client_key] = current_count + 1
    reactions = database.add_roast_reaction(roast_id, emoji)
    return JSONResponse(content={"roast_id": roast_id, "reactions": reactions})


class ComebackRequest(BaseModel):
    message: str
    history: list[dict] = []


@router.post("/roast/{roast_id}/comeback")
@limiter.limit("20/minute")
async def roast_comeback(roast_id: str, payload: ComebackRequest, request: Request) -> JSONResponse:
    """Generate in-character witty comeback when user argues back with the roast."""
    user_msg = payload.message.strip()
    if not user_msg:
        raise HTTPException(status_code=422, detail="Message cannot be empty.")

    roast = database.get_roast(roast_id)
    if not roast:
        if roast_id not in ("demo", "demo-roast", "sample-roast-1"):
            raise HTTPException(status_code=404, detail="Roast not found or expired.")
        lang = language_from_request(request)
        roast = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
    elif isinstance(roast.get("issues"), str):
        import json as _json
        roast = dict(roast)
        try:
            roast["issues"] = _json.loads(roast["issues"])
        except Exception:
            roast["issues"] = []

    lang = language_from_request(request)
    reply = ai_analyzer.generate_roast_comeback(
        roast=roast,
        user_msg=user_msg,
        lang=lang,
        history=payload.history,
    )
    return JSONResponse(content={"ok": True, "reply": reply})


@router.get("/roast/{roast_id}/interview-prep")
@router.post("/roast/{roast_id}/interview-prep")
@limiter.limit("30/minute")
async def get_interview_prep(roast_id: str, request: Request) -> JSONResponse:
    """Generate tough interview trap questions and winning STAR scripts based on roast issues."""
    roast = database.get_roast(roast_id)
    lang = language_from_request(request)
    if not roast:
        if roast_id in ("demo", "demo-roast", "sample-roast-1"):
            roast = SAMPLE_ROAST_RESPONSE if lang == "hi-IN" else ENGLISH_SAMPLE_ROAST_RESPONSE
        else:
            raise HTTPException(status_code=404, detail="Roast not found or expired.")
    elif isinstance(roast.get("issues"), str):
        import json as _json
        roast = dict(roast)
        try:
            roast["issues"] = _json.loads(roast["issues"])
        except Exception:
            roast["issues"] = []

    prep_data = await interview_griller.generate_interview_prep(
        roast_data=roast,
        roast_id=roast_id,
        language=lang,
    )
    return JSONResponse(content={"ok": True, "data": prep_data.model_dump()})


class RescoreBulletRequest(BaseModel):
    original_bullet: str
    edited_bullet: str
    language: Optional[str] = None


def _score_bullet_strength(text: str) -> tuple[int, list[str]]:
    clean = re.sub(r"^[\s•\-\*▪→]+", "", (text or "")).strip()
    if not clean:
        return 10, ["Empty bullet point."]
    lower = clean.lower()
    score = 38
    tips: list[str] = []

    if re.match(r"^(languages|frameworks|skills|tools|technologies|databases)\b", lower):
        return 68, ["Skills list looks clean — keep proving these with metrics inside your Experience bullets."]

    strong_verbs = (
        "built", "architected", "reduced", "increased", "cut", "scaled", "launched",
        "shipped", "optimized", "automated", "designed", "engineered", "led", "drove", "migrated",
        "implemented", "developed", "created", "deployed", "integrated", "managed", "maintained",
        "achieved", "delivered", "spearheaded", "orchestrated", "improved", "boosted", "wrote", "established",
    )
    weak_phrases = ("responsible for", "worked on", "helped with", "assisted", "duties included", "passionate", "hardworking")

    if any(lower.startswith(v) or f" {v} " in lower for v in strong_verbs):
        score += 18
    else:
        tips.append("Start with a strong action verb (e.g., Built, Cut, Scaled, Optimized).")

    if any(w in lower for w in weak_phrases):
        score -= 15
        tips.append("Remove passive phrases like 'responsible for' or 'worked on'.")

    has_metric = bool(re.search(r"\d+(?:\.\d+)?\s*(?:%|\+|x|k|m|b|ms|s|hrs|hours|users|req|rps|₹|\$)|\$\d+|₹\d+", lower))
    if has_metric:
        score += 28
    else:
        tips.append("Add a concrete metric (%, ms, users, revenue, or time saved).")

    if 10 <= len(clean.split()) <= 32:
        score += 10
    elif len(clean.split()) < 6:
        score -= 10
        tips.append("Add brief technical context + outcome.")

    return max(12, min(98, score)), tips


@router.post("/roast/rescore-bullet")
@limiter.limit("30/minute")
async def rescore_bullet(payload: RescoreBulletRequest, request: Request) -> JSONResponse:
    """
    Live interactive bullet re-scorer for ResultsPage.
    Compares original bullet vs user's edited rewrite and returns score delta + feedback.
    """
    edited = (payload.edited_bullet or "").strip()
    if len(edited) < 5:
        raise HTTPException(status_code=422, detail="Edited bullet is too short to score.")

    lang = payload.language or language_from_request(request)
    is_hinglish = lang == "hi-IN"

    before_score, _ = _score_bullet_strength(payload.original_bullet)
    after_score, tips = _score_bullet_strength(edited)
    delta = after_score - before_score

    if delta >= 20:
        feedback = (
            f"🔥 Zabardast upgrade! +{delta} pts — recruiter ab isse skip nahi karega."
            if is_hinglish
            else f"🔥 Massive upgrade! +{delta} pts — strong action + measurable proof."
        )
    elif delta > 0:
        feedback = (
            f"👍 Better (+{delta} pts). " + (tips[0] if tips else "Aur ek metric add karke 85+ le jao!")
            if is_hinglish
            else f"👍 Stronger (+{delta} pts). " + (tips[0] if tips else "Solid improvement!")
        )
    else:
        feedback = (
            "😐 Abhi bhi thoda generic hai. " + (tips[0] if tips else "Exact % ya number daalo.")
            if is_hinglish
            else "😐 Still needs punch. " + (tips[0] if tips else "Add a concrete number or %.")
        )

    return JSONResponse(
        content={
            "ok": True,
            "before_score": before_score,
            "after_score": after_score,
            "delta": delta,
            "feedback": feedback,
        }
    )


class LinkedInRoastRequest(BaseModel):
    text: str
    target_role: Optional[str] = "Software Engineer"
    language: Optional[str] = None


@router.post("/linkedin-roast")
@limiter.limit("20/minute")
async def roast_linkedin_bio(payload: LinkedInRoastRequest, request: Request) -> JSONResponse:
    """
    Zero-upload instant roast for LinkedIn Headlines and About bios.
    Provides brutal critiques + 2 high-converting rewrites.
    """
    clean_text = (payload.text or "").strip()
    if len(clean_text) < 10:
        raise HTTPException(
            status_code=422,
            detail="Please paste at least 10 characters of your LinkedIn headline or bio.",
        )

    lang = payload.language or language_from_request(request)
    is_hinglish = lang == "hi-IN"
    role = (payload.target_role or "Software Engineer").strip()[:80]

    # Try fast AI roast via Gemini or Groq, with deterministic fallback
    ai_result = None
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            import httpx
            import json as _json
            prompt = (
                f"You are a brutally honest tech recruiter roasting a candidate's LinkedIn headline/bio for '{role}'. "
                f"Language style: {'Hinglish (witty Indian tech recruiter)' if is_hinglish else 'Sharp witty English'}. "
                f"Return ONLY valid JSON with keys: "
                f"score (int 10-95), verdict (string max 140 chars), "
                f"critiques (array of 3 short savage strings), "
                f"rewrites (array of 2 high-converting quantified LinkedIn headlines/bios for '{role}').\n\n"
                f"Candidate LinkedIn text:\n{clean_text[:1200]}"
            )
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gemini_key}"
            async with httpx.AsyncClient(timeout=8.0) as client_http:
                resp = await client_http.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
                    },
                )
                if resp.status_code == 200:
                    raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = _json.loads(raw)
                    if isinstance(parsed, dict) and "score" in parsed and "rewrites" in parsed:
                        parsed["score"] = int(max(1, min(100, int(parsed["score"]))))
                        ai_result = parsed
        except Exception as e:
            logger.warning(f"LinkedIn roast AI fallback triggered: {e}")

    if not ai_result:
        lower = clean_text.lower()
        buzzwords = [
            w for w in ("passionate", "enthusiast", "aspiring", "hardworking", "guru", "ninja", "rockstar", "ex-", "learner", "motivated")
            if w in lower
        ]
        has_numbers = bool(re.search(r"\d+[%+kKmMxX]|\d+\s*(users|req|ms|years|projects)", clean_text))
        base_score = 52 - (len(buzzwords) * 9) + (18 if has_numbers else -10) + (8 if len(clean_text) > 40 else -8)
        score = max(14, min(88, base_score))

        if is_hinglish:
            verdict = (
                "Bhai LinkedIn headline hai ya shaadi.com ka bio? Numbers kahan hain? 😭"
                if score < 55
                else "Decent hai boss, par recruiter ko 3 second mein hook karne ke liye proof daalo 🔥"
            )
            critiques = [
                f"Buzzword alert: '{', '.join(buzzwords[:3])}' jaise words har 2nd fresher chipka raha hai."
                if buzzwords
                else "Generic title likhne se search algorithm mein rank nahi milegi.",
                "Ek bhi metric ya real impact number nahi hai (e.g., users, latency, revenue, shipped apps)."
                if not has_numbers
                else "Numbers ache hain, par value proposition aur clear kar sakte ho.",
                "Recruiter ko yeh nahi pata chal raha ki tum kis specific problem ko solve karte ho.",
            ]
        else:
            verdict = (
                "Reads like every other template on LinkedIn. Where is the proof of work? 🤖"
                if score < 55
                else "Solid foundation, but needs sharper metrics to stop a recruiter mid-scroll 🔥"
            )
            critiques = [
                f"Overused fluff detected ({', '.join(buzzwords[:3])}) — recruiters skim right past these."
                if buzzwords
                else "Too generic to rank in recruiter keyword searches.",
                "Zero quantified proof (users served, latency cut, or revenue impacted)."
                if not has_numbers
                else "Good signal, but your core specialty should lead the first 40 characters.",
                "Missing a clear 'what I build + for whom' hook.",
            ]

        rewrites = [
            f"{role} | Building scalable systems & shipping production apps (React, Python, AWS) | Cut API latency 40%+",
            f"{role} | Turning messy problems into fast, reliable products | Open to high-impact engineering roles",
        ]
        ai_result = {
            "score": score,
            "verdict": verdict,
            "critiques": critiques,
            "rewrites": rewrites,
        }

    return JSONResponse(
        content={
            "ok": True,
            "score": int(ai_result.get("score", 45)),
            "verdict": ai_result.get("verdict", ""),
            "critiques": ai_result.get("critiques", [])[:3],
            "rewrites": ai_result.get("rewrites", [])[:2],
        }
    )





