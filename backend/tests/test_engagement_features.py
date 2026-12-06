"""
Tests for new engagement features:
1. Judge Personas (faang_staff, yc_founder, desi_hr)
2. LinkedIn Bio / Headline Instant Roast (/api/linkedin-roast)
3. Interactive Bullet Re-Scorer (/api/roast/rescore-bullet)
"""
from fastapi.testclient import TestClient

from app.main import app
from app.services import ai_analyzer

client = TestClient(app)


def test_persona_instructions_present():
    assert "faang_staff" in ai_analyzer.PERSONA_INSTRUCTIONS
    assert "yc_founder" in ai_analyzer.PERSONA_INSTRUCTIONS
    assert "desi_hr" in ai_analyzer.PERSONA_INSTRUCTIONS


def test_linkedin_roast_endpoint():
    # Too short -> 422
    bad = client.post("/api/linkedin-roast", json={"text": "short"})
    assert bad.status_code == 422

    # Valid fluff headline -> 200 with score, critiques, and 2 rewrites
    resp = client.post(
        "/api/linkedin-roast",
        json={
            "text": "Aspiring Software Engineer | Passionate Tech Enthusiast | Learner",
            "target_role": "Backend Engineer",
            "language": "en-US",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert isinstance(data["score"], int)
    assert len(data["critiques"]) >= 1
    assert len(data["rewrites"]) >= 1


def test_rescore_bullet_endpoint():
    # Too short -> 422
    bad = client.post(
        "/api/roast/rescore-bullet",
        json={"original_bullet": "Worked on API", "edited_bullet": "hi"},
    )
    assert bad.status_code == 422

    # Improved bullet with strong action verb + metric -> positive delta
    resp = client.post(
        "/api/roast/rescore-bullet",
        json={
            "original_bullet": "Responsible for building backend APIs and helping team",
            "edited_bullet": "Architected FastAPI microservices serving 50k users and cut latency by 42%",
            "language": "en-US",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["after_score"] > data["before_score"]
    assert data["delta"] > 0
