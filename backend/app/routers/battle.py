"""
Roast Battle Router — 1-on-1 resume comparison endpoint with comparative AI refereeing.
"""


import json
import os
import re
from typing import Optional

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from app.core.limiter import limiter
from app.db import database
from app.i18n.mapping import DEFAULT_LANGUAGE, language_from_request
from app.routers.roast import _device_fingerprint, MAX_FILE_SIZE
from app.services import ai_analyzer, battle_service, extractor

router = APIRouter(prefix="/api", tags=["battle"])


@router.post("/battle")
@limiter.limit("5/minute")
async def create_battle(
    request: Request,
    fighter1: UploadFile = File(...),
    fighter2: UploadFile = File(...),
) -> JSONResponse:
    """
    Runs both resumes through the analysis pipeline and produces comparative battle verdict.
    """
    # 1. Read files
    try:
        f1_bytes = await fighter1.read()
        f2_bytes = await fighter2.read()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="File upload was interrupted. Please try again.",
        )

    if len(f1_bytes) == 0 or len(f2_bytes) == 0:
        raise HTTPException(
            status_code=422,
            detail="Both fighter resumes must be non-empty valid documents.",
        )

    if len(f1_bytes) > MAX_FILE_SIZE or len(f2_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="One or both files exceed the 5MB limit.",
        )

    # 2. Extract text for Fighter 1
    raw_f1_name = os.path.basename(fighter1.filename or "fighter1.pdf")
    clean_f1_name = re.sub(r"[^\w\.\-]", "_", raw_f1_name)[:120] or "fighter1.pdf"
    try:
        f1_text, _ = extractor.extract_text(
            clean_f1_name, fighter1.content_type or "", f1_bytes
        )
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Fighter 1 file error: {str(e)}")

    # 3. Extract text for Fighter 2
    raw_f2_name = os.path.basename(fighter2.filename or "fighter2.pdf")
    clean_f2_name = re.sub(r"[^\w\.\-]", "_", raw_f2_name)[:120] or "fighter2.pdf"
    try:
        f2_text, _ = extractor.extract_text(
            clean_f2_name, fighter2.content_type or "", f2_bytes
        )
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Fighter 2 file error: {str(e)}")

    lang = language_from_request(request)

    # 4. Analyze both resumes
    try:
        f1_analysis = ai_analyzer.analyze_resume(f1_text, language=lang)
        f2_analysis = ai_analyzer.analyze_resume(f2_text, language=lang)
    except Exception as e:
        raise HTTPException(status_code=500, detail="Failed to analyze resumes during battle.")

    # 5. Comparative battle referee AI
    comparison = battle_service.analyze_battle(f1_analysis, f2_analysis, language=lang)

    fingerprint = _device_fingerprint(request)

    # 6. Save battle to DB
    battle_id = database.save_battle(
        fighter_1_score=f1_analysis["overall_score"],
        fighter_1_band=f1_analysis["band"],
        fighter_1_verdict=f1_analysis["one_line_verdict"],
        fighter_1_issues=f1_analysis["issues"],
        fighter_1_strengths=f1_analysis["strengths"],
        fighter_2_score=f2_analysis["overall_score"],
        fighter_2_band=f2_analysis["band"],
        fighter_2_verdict=f2_analysis["one_line_verdict"],
        fighter_2_issues=f2_analysis["issues"],
        fighter_2_strengths=f2_analysis["strengths"],
        winner=comparison["winner"],
        margin=comparison.get("margin", "close"),
        verdict=comparison["verdict"],
        fighter_1_best_line=comparison.get("fighter_1_best_line", ""),
        fighter_2_best_line=comparison.get("fighter_2_best_line", ""),
        device_fingerprint=fingerprint,
    )

    return JSONResponse(
        content={
            "id": battle_id,
            "fighter_1": {
                "name": clean_f1_name,
                "overall_score": f1_analysis["overall_score"],
                "band": f1_analysis["band"],
                "one_line_verdict": f1_analysis["one_line_verdict"],
                "issues": f1_analysis["issues"][:3],
                "total_issues": len(f1_analysis["issues"]),
                "strengths": f1_analysis["strengths"],
            },
            "fighter_2": {
                "name": clean_f2_name,
                "overall_score": f2_analysis["overall_score"],
                "band": f2_analysis["band"],
                "one_line_verdict": f2_analysis["one_line_verdict"],
                "issues": f2_analysis["issues"][:3],
                "total_issues": len(f2_analysis["issues"]),
                "strengths": f2_analysis["strengths"],
            },
            "winner": comparison["winner"],
            "margin": comparison.get("margin", "close"),
            "verdict": comparison["verdict"],
            "fighter_1_best_line": comparison.get("fighter_1_best_line", ""),
            "fighter_2_best_line": comparison.get("fighter_2_best_line", ""),
        }
    )


@router.get("/battle/{battle_id}")
async def get_battle(battle_id: str) -> JSONResponse:
    """Fetch stored battle by ID."""
    if battle_id in ("demo", "demo-battle", "sample-battle"):
        return JSONResponse(
            content={
                "id": "demo-battle",
                "fighter_1": {
                    "name": "Rohan Mehta",
                    "overall_score": 28,
                    "band": "weak",
                    "one_line_verdict": "Bhai resume hai ya suspense novel? 🕵️",
                    "issues": [
                        {"quoted_text": "Responsible for handling client relationships", "roast": "Handling matlab chai pilate the ya deals close karte the?", "fix": "Managed relationships with 15+ enterprise clients"},
                    ],
                    "total_issues": 3,
                    "strengths": ["Clear section structure", "Good technical degree"],
                },
                "fighter_2": {
                    "name": "Alex Morgan",
                    "overall_score": 68,
                    "band": "mid",
                    "one_line_verdict": "Strong foundation, but numbers need tightening 🚀",
                    "issues": [
                        {"quoted_text": "Leveraged modern cloud tools to drive impact", "roast": "Which cloud tools and how much impact?", "fix": "Deployed AWS Lambda functions handling 1M daily requests"},
                    ],
                    "total_issues": 2,
                    "strengths": ["Quantified outcomes", "Clean formatting"],
                },
                "winner": "fighter_2",
                "margin": 40,
                "verdict": "Alex Morgan takes the round by 40 points with quantified metrics and modern stack proof!",
                "fighter_1_best_line": "B.Tech Computer Science graduate",
                "fighter_2_best_line": "Reduced AWS infrastructure costs by 22%",
                "created_at": "2026-03-01T12:00:00Z",
            }
        )

    b = database.get_battle(battle_id)
    if not b:
        raise HTTPException(
            status_code=404,
            detail="This battle has expired or does not exist.",
        )

    def _parse_json(val):
        if isinstance(val, str):
            try:
                return json.loads(val)
            except Exception:
                return []
        return val or []

    f1_issues = _parse_json(b.get("fighter_1_issues"))
    f2_issues = _parse_json(b.get("fighter_2_issues"))

    return JSONResponse(
        content={
            "id": str(b["id"]),
            "fighter_1": {
                "name": "Fighter 1",
                "overall_score": b["fighter_1_score"],
                "band": b["fighter_1_band"],
                "one_line_verdict": b["fighter_1_verdict"],
                "issues": f1_issues[:3],
                "total_issues": len(f1_issues),
                "strengths": _parse_json(b.get("fighter_1_strengths")),
            },
            "fighter_2": {
                "name": "Fighter 2",
                "overall_score": b["fighter_2_score"],
                "band": b["fighter_2_band"],
                "one_line_verdict": b["fighter_2_verdict"],
                "issues": f2_issues[:3],
                "total_issues": len(f2_issues),
                "strengths": _parse_json(b.get("fighter_2_strengths")),
            },
            "winner": b["winner"],
            "margin": b["margin"],
            "verdict": b["verdict"],
            "fighter_1_best_line": b["fighter_1_best_line"],
            "fighter_2_best_line": b["fighter_2_best_line"],
            "created_at": str(b.get("created_at", "")),
        }
    )
