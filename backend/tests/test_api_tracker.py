from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.storage import InMemoryStorageBackend
from app.models.entities import Case
from app.seeds.synthetic_data import seed_synthetic_data


def test_seed_is_idempotent(migrated_session_factory: sessionmaker[Session]) -> None:
    with migrated_session_factory() as db:
        before = db.scalar(select(func.count(Case.id)))
        seed_synthetic_data(db)
        after = db.scalar(select(func.count(Case.id)))
    assert before == 6
    assert after == 6


def test_health_and_seeded_cases(auth_client: TestClient) -> None:
    assert auth_client.get("/health").json() == {"status": "ok"}

    users = auth_client.get("/users").json()
    assert len(users) == 4

    cases = auth_client.get("/cases").json()
    assert len(cases) == 6
    assert all("status" in c and "missing_count" in c and "timers" in c for c in cases)

    query_cases = auth_client.get("/cases", params={"status": "query_open"}).json()
    assert len(query_cases) == 1
    assert query_cases[0]["timers"]["is_sla_overdue"] is True


def test_create_upload_check_and_transition_flow(
    auth_client: TestClient, memory_storage: InMemoryStorageBackend
) -> None:
    client = auth_client
    users = client.get("/users").json()
    actor_id = users[0]["id"]

    created = client.post(
        "/cases",
        json={
            "patient_name": "Test Synthetic Patient",
            "synthetic_mrn": "SYN-MRN-9999",
            "dob": "1961-05-14",
            "insurer_member_id": "SYN-POL-9999",
            "owner_id": actor_id,
            "actor_id": actor_id,
            "initial_status": "admitted",
        },
    )
    assert created.status_code == 201
    case_data = created.json()
    case_id = case_data["id"]
    assert case_data["missing_count"] == 8
    assert case_data["is_synthetic_rule"] is True

    # Upload discharge summary with unsafe path traversal filename
    upload = client.post(
        f"/cases/{case_id}/documents",
        data={"doc_type": "discharge_summary", "uploaded_by": actor_id},
        files={"file": ("../../evil<script>.pdf", b"%PDF-1.4 synthetic", "application/pdf")},
    )
    assert upload.status_code == 201
    doc = upload.json()
    assert doc["filename"] == "evil_script_.pdf"
    assert len(memory_storage.objects) == 1

    # Presigned download link works
    link_resp = client.get(f"/cases/{case_id}/documents/{doc['id']}/url")
    assert link_resp.status_code == 200
    assert "evil_script_.pdf" in link_resp.json()["url"]

    # Checklist automatically reflects uploaded document
    refreshed = client.get(f"/cases/{case_id}").json()
    assert refreshed["missing_count"] == 7
    satisfied = [i for i in refreshed["checklist_items"] if i["item_key"] == "discharge_summary"]
    assert satisfied[0]["status"] == "satisfied"

    # Manual checklist item update (ward clearance)
    ward_item = [i for i in refreshed["checklist_items"] if i["item_key"] == "ward_clearance"][0]
    patch_item = client.patch(
        f"/cases/{case_id}/checklist-items/{ward_item['id']}",
        json={"status": "satisfied", "actor_id": actor_id},
    )
    assert patch_item.status_code == 200
    assert patch_item.json()["status"] == "satisfied"

    # Re-running /checks preserves manual & doc-backed satisfaction
    checks = client.post(f"/cases/{case_id}/checks")
    assert checks.status_code == 200
    checks_body = checks.json()
    assert len([i for i in checks_body["checklist_items"] if i["status"] == "missing"]) == 6
    assert isinstance(checks_body["findings"], list)

    # Valid status transition sets discharge_ordered_at and appends status_event
    moved = client.patch(
        f"/cases/{case_id}",
        json={"status": "discharge_ordered", "actor_id": actor_id, "note": "Doctor ordered discharge"},
    )
    assert moved.status_code == 200
    moved_data = moved.json()
    assert moved_data["status"] == "discharge_ordered"
    assert moved_data["discharge_ordered_at"] is not None
    assert moved_data["status_events"][0]["to_status"] == "discharge_ordered"
    assert moved_data["status_events"][0]["note"] == "Doctor ordered discharge"

    # Invalid transition rejected
    bad_move = client.patch(
        f"/cases/{case_id}",
        json={"status": "discharged", "actor_id": actor_id, "note": "Skipping"},
    )
    assert bad_move.status_code == 400


def test_upload_rejects_disallowed_mime_and_empty_file(auth_client: TestClient) -> None:
    client = auth_client
    users = client.get("/users").json()
    actor_id = users[0]["id"]
    case_id = client.get("/cases").json()[0]["id"]

    bad_mime = client.post(
        f"/cases/{case_id}/documents",
        data={"doc_type": "discharge_summary", "uploaded_by": actor_id},
        files={"file": ("payload.html", b"<script>alert(1)</script>", "text/html")},
    )
    assert bad_mime.status_code == 400

    empty_file = client.post(
        f"/cases/{case_id}/documents",
        data={"doc_type": "discharge_summary", "uploaded_by": actor_id},
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty_file.status_code == 400
