import io
import os
import tempfile
from pathlib import Path
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.db.session import Base, get_db
from app.api.v1 import documents as documents_router


SQLALCHEMY_DATABASE_URL = "sqlite:///./test_mvp_studypal.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


def _make_pdf_bytes(title: str, pages_paragraphs: list[list[str]]) -> bytes:
    doc = pymupdf.open()
    toc = []
    for idx, paras in enumerate(pages_paragraphs, start=1):
        page = doc.new_page()
        toc.append([1, f"{title} Section {idx}", idx])
        page.insert_textbox((54, 64, 540, 740), "\n\n".join(paras), fontsize=11)
    doc.set_toc(toc)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(autouse=True)
def setup_mvp_test_env(monkeypatch, tmp_path):
    from app.config import settings
    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(documents_router, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()
    if os.path.exists("./test_mvp_studypal.db"):
        try:
            os.remove("./test_mvp_studypal.db")
        except Exception:
            pass


def test_no_login_multi_pdf_topics_and_quiz_flow():
    client = TestClient(app)

    # 1. Even with NO auth header OR a stale garbage Bearer token, endpoints never block with 401/403
    stale_headers = {"Authorization": "Bearer stale.invalid.token"}
    assert client.get("/api/v1/courses").status_code == 200
    assert client.get("/api/v1/courses", headers=stale_headers).status_code == 200

    # 2. Create a course with zero authentication
    c_res = client.post("/api/v1/courses", json={
        "name": "MVP Core Demo Course",
        "description": "Two-PDF topic extraction & quiz flow without login",
    })
    assert c_res.status_code == 201
    course_id = c_res.json()["id"]

    # 3. Upload two distinct PDFs
    pdf1 = _make_pdf_bytes(
        "Neural Networks",
        [
            [
                "Backpropagation computes gradients of the loss function with respect to network weights using the chain rule.",
                "Stochastic Gradient Descent iteratively updates neural network parameters in the opposite direction of the gradient.",
                "Activation functions such as ReLU introduce non-linearity so multilayer networks can learn complex representations.",
            ],
            [
                "Batch Normalization stabilizes hidden layer distributions and accelerates deep neural network convergence.",
                "Dropout randomly disables neuron activations during training to prevent feature coadaptation and overfitting.",
                "Cross-Entropy Loss measures divergence between predicted class probabilities and ground-truth labels.",
            ],
        ],
    )
    pdf2 = _make_pdf_bytes(
        "Distributed Consensus",
        [
            [
                "Raft Consensus achieves fault-tolerant state machine replication by electing a single deterministic cluster leader.",
                "Leader Election relies on randomized election timeouts so split votes resolve quickly across peer nodes.",
                "Log Replication ensures committed entries persist across a majority quorum of cluster followers.",
            ],
            [
                "Byzantine Fault Tolerance enables distributed nodes to reach agreement even when arbitrary participants fail maliciously.",
                "Vector Clocks track partial causal ordering of concurrent events across asynchronous distributed processes.",
                "Consistent Hashing distributes partition keys around a ring to minimize key remapping during node scaling.",
            ],
        ],
    )

    up1 = client.post(
        f"/api/v1/courses/{course_id}/documents",
        files={"file": ("neural_nets.pdf", io.BytesIO(pdf1), "application/pdf")},
    )
    assert up1.status_code == 202

    up2 = client.post(
        f"/api/v1/courses/{course_id}/documents",
        files={"file": ("distributed_consensus.pdf", io.BytesIO(pdf2), "application/pdf")},
    )
    assert up2.status_code == 202

    # 4. Verify topics & rich structured topic content across both PDFs
    topics_res = client.get(f"/api/v1/courses/{course_id}/topics", headers=stale_headers)
    assert topics_res.status_code == 200
    topics = topics_res.json()
    assert len(topics) >= 2
    assert all(t["summary"] for t in topics)

    first_topic = topics[0]
    detail_res = client.get(f"/api/v1/topics/{first_topic['id']}/related-content")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["summary"]
    assert len(detail["representative_chunks"]) > 0
    assert all(c["document_id"] and c["document_title"] for c in detail["representative_chunks"])
    assert len(detail["document_breakdown"]) >= 1
    assert len(detail["key_points"]) >= 1

    # 5. Start and complete a quiz without login
    q_session = client.post(f"/api/v1/courses/{course_id}/quizzes/sessions", json={
        "question_count": 5,
    })
    assert q_session.status_code == 201
    s_data = q_session.json()
    assert s_data["total_questions"] >= 3

    for q in s_data["questions"]:
        ans = client.post(f"/api/v1/quiz-sessions/{s_data['session_id']}/answers", json={
            "question_id": q["id"],
            "selected_option_index": 0,
        })
        assert ans.status_code == 200

    done = client.post(f"/api/v1/quiz-sessions/{s_data['session_id']}/submit")
    assert done.status_code == 200
    assert client.get(f"/api/v1/courses/{course_id}/progress").status_code == 200
    assert client.get(f"/api/v1/courses/{course_id}/recommendations").status_code == 200

    # 6. Verify /health/ready exposes storage_mode and is_ephemeral
    health = client.get("/api/v1/health/ready")
    assert health.status_code == 200
    assert "is_ephemeral" in health.json()
    assert "storage_mode" in health.json()


def test_postgres_url_normalization_and_blob_fallback(monkeypatch, tmp_path):
    from app.config import Settings
    from app.db.models import Document, DocumentBlob

    monkeypatch.setenv("POSTGRES_URL", "postgres://user:pass@ep-cool-db.us-east-2.aws.neon.tech/neondb?sslmode=require&pgbouncer=true")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    s = Settings()
    normalized = s.get_database_url()
    assert normalized.startswith("postgresql+psycopg2://user:pass@")
    assert "sslmode=require" in normalized
    assert "pgbouncer" not in normalized

    # Simulate container B where local /tmp file is absent but DocumentBlob exists in DB
    client = TestClient(app)
    c_res = client.post("/api/v1/courses", json={"name": "Serverless Blob Test"})
    course_id = c_res.json()["id"]
    pdf_bytes = _make_pdf_bytes("BlobDoc", [["Memory virtualization allows containers to share physical RAM safely across workloads."]])

    monkeypatch.setenv("VERCEL", "1")
    up_res = client.post(
        f"/api/v1/courses/{course_id}/documents",
        files={"file": ("blob_doc.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
    )
    assert up_res.status_code == 202
    doc_id = up_res.json()["id"]

    db = TestingSessionLocal()
    try:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        blob = db.query(DocumentBlob).filter(DocumentBlob.document_id == doc_id).first()
        assert blob is not None
        assert len(blob.content_bytes) == len(pdf_bytes)
        if os.path.exists(doc.storage_identifier):
            os.remove(doc.storage_identifier)
    finally:
        db.close()

    # File download must still succeed from DocumentBlob even when local file is gone
    dl = client.get(f"/api/v1/documents/{doc_id}/file")
    assert dl.status_code == 200
    assert dl.content == pdf_bytes


def test_presign_from_storage_and_embedding_fallback(monkeypatch, tmp_path):
    from app.services import supabase_storage
    from app.api.v1 import search as search_router
    from app.ml.content import retrieval as retrieval_mod

    client = TestClient(app)
    c_res = client.post("/api/v1/courses", json={"name": "Storage & Search Fallback Test"})
    course_id = c_res.json()["id"]

    # 1. Presign disabled locally when SUPABASE_SERVICE_ROLE_KEY is unset
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    p0 = client.post(f"/api/v1/courses/{course_id}/documents/presign", json={"filename": "notes.pdf", "file_size_bytes": 1024})
    assert p0.status_code == 200
    assert p0.json()["direct_upload"] is False

    # 2. Presign & from-storage enabled when Supabase Storage env vars are set
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test_service_key")
    pdf_bytes = _make_pdf_bytes("StorageDoc", [[
        "Dijkstra shortest path algorithm computes minimum cost paths across weighted directed graphs with non-negative edge weights efficiently using a priority queue.",
        "Bellman Ford handles negative edge weights by relaxing every graph edge iteratively across all vertices and detecting negative weight cycles in distributed routing protocols.",
    ]])

    monkeypatch.setattr(supabase_storage, "create_signed_upload_url", lambda object_key, bucket=None: f"https://example.supabase.co/storage/v1/object/upload/sign/studypal-docs/{object_key}?token=abc")
    monkeypatch.setattr(supabase_storage, "download_object_to_path", lambda object_key, dest_path, bucket=None: (dest_path.parent.mkdir(parents=True, exist_ok=True), dest_path.write_bytes(pdf_bytes))[-1])
    monkeypatch.setattr(supabase_storage, "create_signed_download_url", lambda object_key, bucket=None, expires_in=300: f"https://example.supabase.co/storage/v1/object/sign/studypal-docs/{object_key}?token=dl")
    monkeypatch.setattr(supabase_storage, "delete_object", lambda object_key, bucket=None: None)

    p1 = client.post(f"/api/v1/courses/{course_id}/documents/presign", json={"filename": "graphs.pdf", "file_size_bytes": len(pdf_bytes)})
    assert p1.status_code == 200
    assert p1.json()["direct_upload"] is True
    obj_key = p1.json()["object_key"]

    reg = client.post(f"/api/v1/courses/{course_id}/documents/from-storage", json={
        "original_filename": "graphs.pdf",
        "object_key": obj_key,
        "bucket": "studypal-docs",
        "file_size_bytes": len(pdf_bytes),
    })
    assert reg.status_code == 202
    doc_id = reg.json()["id"]

    # File redirect points to Supabase Storage signed download URL
    dl = client.get(f"/api/v1/documents/{doc_id}/file", follow_redirects=False)
    assert dl.status_code == 307
    assert "token=dl" in dl.headers["location"]

    # 3. Search fallback when dense embedding model is unavailable on serverless
    monkeypatch.setattr(retrieval_mod, "get_embedding_model", lambda: None)
    monkeypatch.setattr(search_router, "get_embedding_model", lambda: None)
    cfg = client.get(f"/api/v1/courses/{course_id}/search/config")
    assert cfg.status_code == 200
    assert cfg.json()["dense_available"] is False

    s_res = client.post(f"/api/v1/courses/{course_id}/search", json={
        "query": "Dijkstra shortest path",
        "retrieval_method": "embedding",
        "top_k": 3,
    })
    assert s_res.status_code == 200
    assert s_res.json()["retrieval_method_used"] == "tfidf"
    assert s_res.json()["total_results"] >= 1
    assert s_res.json()["results"][0]["similarity_score"] > 0.0


def test_split_stage_serverless_indexing_and_resume_recovery(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    client = TestClient(app)

    h_res = client.get("/api/v1/health/ready")
    assert h_res.status_code == 200
    assert h_res.json()["serverless_sync"] is True

    c_res = client.post("/api/v1/courses", json={"name": "Split Stage Serverless Test"})
    assert c_res.status_code == 201
    course_id = c_res.json()["id"]

    pdf_bytes = _make_pdf_bytes(
        "Optimization",
        [
            [
                "Simplex method traverses vertices of a convex polytope to maximize linear objective functions under inequality constraints across polyhedral feasible regions.",
                "Duality theory pairs every primal linear program with a symmetric dual formulation whose optimal objective bounds coincide tightly at equilibrium convergence.",
            ],
            [
                "Interior point barrier algorithms follow a smooth central path strictly inside the feasible region for reliable polynomial-time numerical convergence.",
                "Complementary slackness characterizes optimal primal dual variable pairs whenever structural constraint margins remain strictly positive.",
            ],
            [
                "Lagrange multipliers capture marginal sensitivity of constrained extrema with respect to equality constraint perturbations across differentiable manifolds.",
                "Karush-Kuhn-Tucker conditions generalize first-order optimality criteria to nonlinear programming problems with mixed inequality constraints.",
            ],
            [
                "Gradient descent and quasi-Newton BFGS Hessian updates accelerate smooth unconstrained numerical optimization rapidly in practice.",
                "Conjugate gradient directions avoid orthogonal zig-zagging on ill-conditioned quadratic surfaces without storing dense Hessian matrices.",
            ],
        ],
    )

    # 1. Stage 1: defer_indexing=true extracts pages & chunks without clustering yet
    up1 = client.post(
        f"/api/v1/courses/{course_id}/documents?defer_indexing=true",
        files={"file": ("opt_book.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
    )
    assert up1.status_code == 202
    doc1 = up1.json()
    doc1_id = doc1["id"]
    assert doc1["processing_status"] == "processing"
    assert doc1["progress_pct"] == 75
    assert doc1["chunk_count"] >= 2
    assert len(client.get(f"/api/v1/courses/{course_id}/topics").json()) == 0

    # 2. Stage 2: recluster with generate_quizzes=false discovers topics cleanly
    rec = client.post(
        f"/api/v1/courses/{course_id}/topics/recluster",
        json={"generate_quizzes": False},
    )
    assert rec.status_code == 200
    assert rec.json()["n_clusters"] >= 2
    assert len(client.get(f"/api/v1/courses/{course_id}/quizzes").json()) == 0
    doc1_mid = client.get(f"/api/v1/documents/{doc1_id}").json()
    assert doc1_mid["processing_status"] == "processing"
    assert doc1_mid["progress_pct"] == 90

    # 3. Stage 3: generate quizzes finalizes docs automatically to 100% Ready
    qgen = client.post(
        f"/api/v1/courses/{course_id}/quizzes/generate",
        json={"questions_per_topic": 4, "replace_extracted": False},
    )
    assert qgen.status_code == 200
    assert qgen.json()["total_active_questions"] >= 4
    doc1_done = client.get(f"/api/v1/documents/{doc1_id}").json()
    assert doc1_done["processing_status"] == "completed"
    assert doc1_done["progress_pct"] == 100

    # 4. Simulate a second paused upload recovered via /complete-indexing
    pdf2 = _make_pdf_bytes(
        "Dynamic Programming",
        [[
            "Bellman optimality principle decomposes multistage decision problems recursively into overlapping subproblems across discrete states.",
            "Value iteration updates optimal cost-to-go estimates iteratively until uniform convergence across the state space.",
            "Policy iteration alternates exact policy evaluation with greedy policy improvement in finite Markov decision processes.",
        ]],
    )
    up2 = client.post(
        f"/api/v1/courses/{course_id}/documents?defer_indexing=true",
        files={"file": ("dp_notes.pdf", io.BytesIO(pdf2), "application/pdf")},
    )
    assert up2.status_code == 202
    doc2_id = up2.json()["id"]
    assert up2.json()["processing_status"] == "processing"

    resumed = client.post(f"/api/v1/documents/{doc2_id}/complete-indexing")
    assert resumed.status_code == 200
    assert resumed.json()["processing_status"] == "completed"
    assert resumed.json()["progress_pct"] == 100
