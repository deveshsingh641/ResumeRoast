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


def test_javascript_no_false_positive_spellcheck():
    resume_text = (
        "Alex Kumar\nSoftware Engineer\nExperience:\n"
        "Built modular REST APIs using Node.js and Express.\n"
        "Implemented JWT authentication and RBAC in React.\n"
        "Skills:\nLanguages (OOP): C++, Python, JavaScript (ES6+), TypeScript, SQL\n"
    )
    res = ai_analyzer._generate_fallback_roast(resume_text, language="en-US")
    for iss in res.get("issues", []):
        assert iss.get("category") != "typo", f"False-positive typo on valid JavaScript skill: {iss}"


def test_rescore_bullet_recognizes_implemented_and_skills():
    resp = client.post(
        "/api/roast/rescore-bullet",
        json={
            "original_bullet": "• Implemented JWT authentication and RBAC",
            "edited_bullet": "• Implemented JWT authentication and RBAC serving 25k users with 99.9% uptime",
            "language": "en-US",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["after_score"] >= 80
    assert data["delta"] > 0

