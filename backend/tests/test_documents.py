import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.user import User


def test_upload_txt_document_indexes_chunks_with_random_filename(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    test_settings: Settings,
) -> None:
    content = b"Company policy: all engineers get 20 paid vacation days."
    headers = auth_headers_for(standard_user)
    response = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("../../secret-folder/handbook.txt", content, "text/plain")},
        data={"visibility": "private", "title": "  Engineering Handbook  "},
    )

    assert response.status_code == 202
    body = response.json()
    assert body["title"] == "Engineering Handbook"
    assert body["original_filename"] == "handbook.txt"
    assert body["file_type"] == "txt"
    assert body["file_size"] == len(content)
    assert body["visibility"] == "private"
    assert "stored_filename" not in body

    doc = db_session.get(Document, uuid.UUID(body["id"]))
    assert doc is not None
    assert doc.stored_filename != "handbook.txt"
    assert doc.stored_filename.endswith(".txt")
    saved_path = Path(test_settings.upload_dir) / doc.stored_filename
    assert saved_path.exists()
    chunks = list(db_session.scalars(select(Chunk).where(Chunk.document_id == doc.id)).all())
    assert len(chunks) == 1
    assert doc.status == "ready"


def test_upload_rejects_invalid_extension_mime_or_spoofed_bytes(
    client: TestClient,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    headers = auth_headers_for(standard_user)

    bad_ext = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("script.py", b"print('hi')", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"

    bad_mime = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("doc.pdf", b"%PDF-1.4", "text/plain")},
    )
    assert bad_mime.status_code == 400
    assert bad_mime.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"

    spoofed_pdf = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("doc.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert spoofed_pdf.status_code == 400
    assert spoofed_pdf.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_upload_duplicate_file_returns_409(
    client: TestClient,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    headers = auth_headers_for(standard_user)
    payload = b"Unique onboarding guide text."
    first = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("guide.txt", payload, "text/plain")},
    )
    assert first.status_code == 202

    dup = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("guide_copy.txt", payload, "text/plain")},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE_DOCUMENT"


def test_private_document_visibility_and_delete_permissions(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    second_user: User,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    test_settings: Settings,
) -> None:
    owner_headers = auth_headers_for(standard_user)
    other_headers = auth_headers_for(second_user)
    admin_headers = auth_headers_for(admin_user)

    upload = client.post(
        "/api/v1/documents",
        headers=owner_headers,
        files={"file": ("private.md", b"# Private Memo\nTop secret.", "text/markdown")},
        data={"visibility": "private"},
    )
    assert upload.status_code == 202
    doc_id = upload.json()["id"]

    # Another regular user cannot read, modify, or delete a private document.
    assert client.get(f"/api/v1/documents/{doc_id}", headers=other_headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/documents/{doc_id}",
            headers=other_headers,
            json={"visibility": "shared"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=other_headers).status_code == 403

    # Owner switches visibility to shared -> second user can read, still cannot delete.
    share_resp = client.patch(
        f"/api/v1/documents/{doc_id}",
        headers=owner_headers,
        json={"visibility": "shared"},
    )
    assert share_resp.status_code == 200
    assert share_resp.json()["visibility"] == "shared"
    assert client.get(f"/api/v1/documents/{doc_id}", headers=other_headers).status_code == 200
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=other_headers).status_code == 403

    doc = db_session.get(Document, uuid.UUID(doc_id))
    assert doc is not None
    stored_path = Path(test_settings.upload_dir) / doc.stored_filename
    assert stored_path.exists()

    # Admin can delete any document and removes the stored file.
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=admin_headers).status_code == 204
    assert not stored_path.exists()
    assert client.get(f"/api/v1/documents/{doc_id}", headers=owner_headers).status_code == 404
