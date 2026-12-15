import asyncio
import httpx

import app as medilo_app


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _run():
        transport = httpx.ASGITransport(app=medilo_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_run())


def test_health_check():
    res = _request("GET", "/")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_upload_rejects_non_pdf():
    res = _request(
        "POST",
        "/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"language": "en"},
    )
    assert res.status_code == 400
    assert "PDF" in res.json()["error"]


def test_delete_report_removes_context_and_returns_404_after():
    report_id = "test-delete-1234"
    medilo_app.REPORT_CONTEXTS[report_id] = {
        "ready": True,
        "status": "Complete",
        "summary_data": {"narrative_summary": "Test"},
        "language": "en",
    }

    del_res = _request("DELETE", f"/report/{report_id}")
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "deleted"

    get_res = _request("GET", f"/report/{report_id}")
    assert get_res.status_code == 404


def test_check_rate_limit_allows_initial_question():
    res = _request(
        "POST",
        "/check-rate-limit",
        json={"reportId": "rate-test-report", "question": "What is my HbA1c?"},
    )
    assert res.status_code == 200
    assert res.json()["allowed"] is True


def test_demo_report_seeds_verified_metrics_and_supports_cleanup():
    res = _request("POST", "/demo-report", json={"language": "en"})
    assert res.status_code == 200
    body = res.json()
    assert body["ready"] is True
    assert body["reportId"].startswith("demo-")
    metrics = body["data"]["clinical_metrics"]
    assert len(metrics) >= 5
    assert any(m["label"] == "Hba1C" or m["label"].lower() == "hba1c" for m in metrics)
    assert all(m["verified"] is True for m in metrics)

    del_res = _request("DELETE", f"/report/{body['reportId']}")
    assert del_res.status_code == 200


def test_translate_demo_report_switches_between_english_and_hindi():
    demo_res = _request("POST", "/demo-report", json={"language": "en"})
    assert demo_res.status_code == 200
    report_id = demo_res.json()["reportId"]

    hi_res = _request("POST", "/translate-report", json={"reportId": report_id, "language": "hi"})
    assert hi_res.status_code == 200
    hi_body = hi_res.json()
    assert hi_body["language"] == "hi"
    assert "रमेश" in hi_body["data"]["narrative_summary"]

    en_res = _request("POST", "/translate-report", json={"reportId": report_id, "language": "en"})
    assert en_res.status_code == 200
    assert "Ramesh" in en_res.json()["data"]["narrative_summary"]

    _request("DELETE", f"/report/{report_id}")


def test_ask_followup_enforces_rate_limit():
    report_id = "rate-limit-followup-1"
    medilo_app.REPORT_CONTEXTS[report_id] = {
        "ready": True,
        "status": "Complete",
        "raw_text": "[Page 1]\nHbA1c | 6.5%\n",
        "summary_data": {"clinical_metrics": []},
        "language": "en",
    }
    medilo_app.RATE_LIMIT_STATE["report_asks"][report_id] = [
        (medilo_app.time(), f"q{i}") for i in range(medilo_app.RATE_LIMIT_CONFIG["per_report"]["max"])
    ]

    res = _request(
        "POST",
        "/ask-followup",
        json={"reportId": report_id, "question": "What is my HbA1c?", "language": "en", "includeVoice": False},
    )
    assert res.status_code == 429
    assert res.json()["reason"] == "rate_limited"
    assert res.json()["retry_after"] >= 1

    medilo_app.RATE_LIMIT_STATE["report_asks"].pop(report_id, None)
    medilo_app.REPORT_CONTEXTS.pop(report_id, None)


def test_local_auth_and_per_user_history_isolation():
    import uuid

    suffix = uuid.uuid4().hex[:6]
    user_a = f"usera_{suffix}"
    user_b = f"userb_{suffix}"

    reg_a = _request("POST", "/auth/register", json={"username": user_a, "password": "secret123", "displayName": "User A"})
    assert reg_a.status_code == 200
    token_a = reg_a.json()["token"]
    assert reg_a.json()["user"]["username"] == user_a

    login_a = _request("POST", "/auth/login", json={"username": user_a, "password": "secret123"})
    assert login_a.status_code == 200
    token_a = login_a.json()["token"]

    me_a = _request("GET", "/auth/me", headers={"Authorization": f"Bearer {token_a}"})
    assert me_a.status_code == 200
    assert me_a.json()["user"]["username"] == user_a

    reg_b = _request("POST", "/auth/register", json={"username": user_b, "password": "secret123", "displayName": "User B"})
    assert reg_b.status_code == 200
    token_b = reg_b.json()["token"]

    demo_a = _request("POST", "/demo-report", json={"language": "en"}, headers={"Authorization": f"Bearer {token_a}"})
    assert demo_a.status_code == 200
    rid_a = demo_a.json()["reportId"]

    hist_a = _request("GET", "/history", headers={"Authorization": f"Bearer {token_a}"})
    assert hist_a.status_code == 200
    assert any(item["reportId"] == rid_a for item in hist_a.json()["items"])

    hist_b = _request("GET", "/history", headers={"Authorization": f"Bearer {token_b}"})
    assert hist_b.status_code == 200
    assert all(item["reportId"] != rid_a for item in hist_b.json()["items"])

    forbidden = _request("GET", f"/report/{rid_a}", headers={"Authorization": f"Bearer {token_b}"})
    assert forbidden.status_code == 403

    del_a = _request("DELETE", f"/report/{rid_a}", headers={"Authorization": f"Bearer {token_a}"})
    assert del_a.status_code == 200


def test_single_server_api_prefix_and_frontend_serving():
    import os

    h1 = _request("GET", "/health")
    assert h1.status_code == 200
    assert h1.json()["status"] == "ok"

    h2 = _request("GET", "/api/health")
    assert h2.status_code == 200
    assert h2.json()["status"] == "ok"

    if os.path.isfile(medilo_app.FRONTEND_INDEX_FILE):
        html_res = _request("GET", "/", headers={"Accept": "text/html"})
        assert html_res.status_code == 200
        assert "<html" in html_res.text.lower()
