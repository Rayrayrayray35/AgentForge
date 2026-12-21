from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_draft_create_validate_publish() -> None:
    draft = client.post("/api/specs/draft", json={"prompt": "Every Monday summarize security advisories from approved sources"}).json()
    assert "search_web" in draft["tools"]
    assert "send_digest" in draft["tools"]

    created = client.post("/api/specs", json=draft).json()
    assert created["status"] == "draft"
    assert created["version"] == 1

    validation = client.post(f"/api/specs/{created['id']}/validate").json()
    assert validation["valid"] is True
    assert validation["errors"] == []

    published = client.post(f"/api/specs/{created['id']}/publish").json()
    assert published["status"] == "published"


def test_revision_creates_new_version() -> None:
    draft = client.post("/api/specs/draft", json={"prompt": "Read an RSS feed and send a digest"}).json()
    created = client.post("/api/specs", json=draft).json()

    revised = client.post(
        f"/api/specs/{created['id']}/revisions",
        json={**draft, "name": "RSS security briefing"},
    ).json()
    assert revised["id"] == created["id"]
    assert revised["version"] == 2
    assert revised["name"] == "RSS security briefing"


def test_publish_requires_validation() -> None:
    draft = client.post("/api/specs/draft", json={"prompt": "Summarize a feed"}).json()
    created = client.post("/api/specs", json=draft).json()
    response = client.post(f"/api/specs/{created['id']}/publish")
    assert response.status_code == 409
