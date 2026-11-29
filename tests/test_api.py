"""Тести HTTP API (потребують fastapi + httpx; без них пропускаються)."""
import json

from tests.conftest import INGEST, READ

GOOD = {"timestamp": "2026-11-28T10:00:00Z", "level": "INFO", "source": "svc", "message": "hello"}


def test_health_ok_and_degraded(client, repo):
    assert client.get("/health").status_code == 200
    repo.available = False
    r = client.get("/health")
    assert r.status_code == 503 and r.json()["database"] == "down"


def test_auth_required_and_keys_are_separate(client):
    assert client.post("/api/v1/logs", json=GOOD).status_code == 401
    assert client.post("/api/v1/logs", json=GOOD, headers=READ).status_code == 401
    assert client.post("/api/v1/logs", json=GOOD, headers=INGEST).status_code == 200
    assert client.get("/api/v1/logs").status_code == 401
    assert client.get("/api/v1/logs", headers=INGEST).status_code == 401
    assert client.get("/api/v1/logs", headers=READ).status_code == 200


def test_ingest_json_partial_failure_returns_200_with_errors(client):
    r = client.post("/api/v1/logs", json=[GOOD, {"message": "x"}], headers=INGEST)
    body = r.json()
    assert r.status_code == 200 and (body["accepted"], body["failed"]) == (1, 1)
    assert body["errors"][0]["index"] == 2


def test_ingest_all_invalid_returns_422(client):
    r = client.post("/api/v1/logs/text", content="garbage", headers={**INGEST, "Content-Type": "text/plain"})
    assert r.status_code == 422 and r.json()["failed"] == 1


def test_ingest_text(client):
    line = "2026-11-28 10:00:01,120 [INFO] billing: ok user=5"
    r = client.post("/api/v1/logs/text", content=line.encode("utf-8"), headers=INGEST)
    assert r.json()["accepted"] == 1
    item = client.get("/api/v1/logs", headers=READ).json()["items"][0]
    assert item["source"] == "billing" and item["attributes"] == {"user": "5"}


def test_file_import_txt_and_json(client):
    txt = b"2026-11-28 10:00:01,120 [INFO] a: one\n2026-11-28 10:00:02,120 [ERROR] a: two\nbroken"
    r = client.post("/api/v1/import", files={"file": ("x.txt", txt)}, headers=INGEST)
    assert (r.json()["accepted"], r.json()["failed"]) == (2, 1)
    r = client.post("/api/v1/import", files={"file": ("x.json", json.dumps([GOOD]).encode())}, headers=INGEST)
    assert r.json()["accepted"] == 1


def test_oversized_batch_and_body(client, settings):
    big = [{**GOOD, "message": f"m{i}"} for i in range(settings.max_batch_size + 1)]
    assert client.post("/api/v1/logs", json=big, headers=INGEST).status_code == 413


def test_list_filters_sorting_pagination(client):
    batch = [{**GOOD, "message": f"m{i}", "level": "ERROR" if i % 2 else "INFO",
              "timestamp": f"2026-11-28T10:00:{i:02d}Z"} for i in range(10)]
    client.post("/api/v1/logs", json=batch, headers=INGEST)
    r = client.get("/api/v1/logs", params={"level": "ERROR", "sort_by": "timestamp", "order": "asc",
                                           "page_size": 2, "page": 2}, headers=READ).json()
    assert r["total"] == 5 and r["pages"] == 3 and [i["message"] for i in r["items"]] == ["m5", "m7"]
    assert client.get("/api/v1/logs", params={"level": "NOPE"}, headers=READ).status_code == 422
    assert client.get("/api/v1/logs", params={"sort_by": "password"}, headers=READ).status_code == 422
    assert client.get("/api/v1/logs", params={"from": "2026-12-01T00:00:00Z", "to": "2026-11-01T00:00:00Z"},
                      headers=READ).status_code == 422


def test_export_csv_json_with_filters(client):
    client.post("/api/v1/logs", json=[GOOD, {**GOOD, "level": "ERROR", "message": "Помилка"}], headers=INGEST)
    r = client.get("/api/v1/logs/export", params={"format": "csv", "level": "ERROR"}, headers=READ)
    assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    text = r.content.decode("utf-8-sig")
    assert "Помилка" in text and "hello" not in text
    r = client.get("/api/v1/logs/export", params={"format": "json"}, headers=READ)
    assert len(json.loads(r.content)) == 2
    assert client.get("/api/v1/logs/export").status_code == 401


def test_database_down_gives_503_with_retry_after(client, repo):
    repo.available = False
    r = client.post("/api/v1/logs", json=GOOD, headers=INGEST)
    assert r.status_code == 503 and r.headers["retry-after"]
    assert client.get("/api/v1/logs", headers=READ).status_code == 503
    assert client.get("/api/v1/logs/export", headers=READ).status_code == 503
    repo.available = True
    assert client.post("/api/v1/logs", json=GOOD, headers=INGEST).status_code == 200


def test_ui_served(client):
    assert client.get("/ui/").status_code == 200
