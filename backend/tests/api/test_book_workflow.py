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


SQLALCHEMY_DATABASE_URL = "sqlite:///./test_book_studypal.db"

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


def _build_synthetic_textbook_pdf(dest_path: Path) -> bytes:
    """Create a realistic 24-page multi-chapter textbook PDF with TOC and repeated running headers."""
    chapters = [
        (
            "Chapter 1: Process Scheduling and Threads",
            [
                "Process Scheduling determines which ready runnable thread receives CPU execution time on a multicore processor.",
                "Context Switching saves the register state and program counter of the running thread before loading the next thread state.",
                "Round Robin is a preemptive scheduling policy that assigns a fixed time quantum to each process in a circular queue.",
                "Priority Inversion occurs when a low-priority task holds a shared mutex needed by a high-priority task.",
                "Deadlock is a blocking state where a set of processes wait indefinitely for resources held by other processes in the cycle.",
                "Semaphore Synchronization coordinates concurrent access to shared critical sections using atomic wait and signal counters.",
            ],
        ),
        (
            "Chapter 2: Virtual Memory and Paging",
            [
                "Virtual Memory isolates process address spaces by translating virtual page numbers into physical frame addresses.",
                "Page Table stores the mapping between virtual pages and physical memory frames alongside dirty and protection bits.",
                "Translation Lookaside Buffer is a fast associative cache that stores recent virtual-to-physical address translations.",
                "Page Fault occurs when a running program accesses a virtual page not currently resident in physical main memory.",
                "Demand Paging loads disk pages into RAM lazily only when first referenced by an executing instruction.",
                "Thrashing describes severe system slowdown when excessive page replacement saturates disk bandwidth.",
            ],
        ),
        (
            "Chapter 3: Relational Databases and Indexing",
            [
                "B-Tree Indexing maintains balanced multi-way search trees to guarantee logarithmic disk lookup times on sorted keys.",
                "Write-Ahead Logging ensures transaction durability by recording modification records to stable storage before page flush.",
                "Two-Phase Locking enforces conflict serializability by separating lock acquisition from lock release phases.",
                "Database Normalization decomposes tables to eliminate redundant storage anomalies and preserve functional dependencies.",
                "Query Optimization evaluates alternative relational algebra execution plans using table cardinality histograms.",
                "Snapshot Isolation gives each concurrent transaction a consistent point-in-time view without blocking readers.",
            ],
        ),
        (
            "Chapter 4: Computer Networks and Transport Protocols",
            [
                "Packet Switching divides application streams into discrete frames forwarded hop-by-hop across shared routers.",
                "Congestion Control regulates sender transmission rate using additive-increase multiplicative-decrease window updates.",
                "Sliding Window enables pipelined reliable byte delivery by tracking unacknowledged sequence numbers in flight.",
                "Domain Name System resolves hierarchical human-readable hostnames into routable IP network addresses.",
                "Transport Layer Security establishes authenticated encrypted channels using asymmetric key exchange and symmetric ciphers.",
                "Shortest Path Routing computes minimum-cost forwarding tables using Dijkstra link-state graph algorithms.",
            ],
        ),
    ]

    doc = pymupdf.open()
    toc = []
    page_num = 1
    for ch_idx, (title, sentences) in enumerate(chapters, start=1):
        toc.append([1, title, page_num])
        for p_offset in range(6):
            page = doc.new_page()
            # Running header + footer across all 24 pages
            body = [
                "Foundations of Modern Computing Systems — Third Edition",
                f"{title} (Part {p_offset + 1})",
                "",
            ]
            # Write substantial distinct prose per page so chunker produces >= 24 chunks
            for s in sentences:
                body.append(s)
            body.append(
                f"In practical implementations covered on section {ch_idx}.{p_offset + 1}, engineers measure "
                f"throughput, tail latency, and memory overhead across realistic workloads to validate {title.split(': ')[1].lower()}."
            )
            body.append(f"Page {page_num}")
            page.insert_text((54, 64), "\n\n".join(body), fontsize=10.5)
            page_num += 1

    doc.set_toc(toc)
    pdf_bytes = doc.tobytes()
    dest_path.write_bytes(pdf_bytes)
    doc.close()
    return pdf_bytes


@pytest.fixture(autouse=True)
def setup_book_test_env(monkeypatch, tmp_path):
    from app.config import settings
    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(documents_router, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()
    if os.path.exists("./test_book_studypal.db"):
        try:
            os.remove("./test_book_studypal.db")
        except Exception:
            pass


def test_full_pdf_book_end_to_end_workflow():
    client = TestClient(app)

    # 1. Register user & create course
    reg = client.post("/api/v1/auth/register", json={
        "email": "prof@university.edu",
        "password": "professorpassword123",
        "display_name": "Prof. Testing",
    })
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    course_res = client.post("/api/v1/courses", json={
        "name": "Systems & Networks Textbook",
        "description": "Full book upload verification",
    }, headers=headers)
    assert course_res.status_code == 201
    course_id = course_res.json()["id"]

    # 2. Generate and upload a 24-page multi-chapter PDF book
    with tempfile.TemporaryDirectory() as tmpdir:
        pdf_path = Path(tmpdir) / "systems_book.pdf"
        pdf_bytes = _build_synthetic_textbook_pdf(pdf_path)

        upload_res = client.post(
            f"/api/v1/courses/{course_id}/documents",
            files={"file": ("systems_book.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
            headers=headers,
        )
        assert upload_res.status_code == 202
        doc_id = upload_res.json()["id"]

    # 3. Verify book ingestion completed with pages, TOC, and chunks
    doc_detail = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
    assert doc_detail.status_code == 200
    doc_json = doc_detail.json()
    assert doc_json["processing_status"] == "completed"
    assert doc_json["progress_pct"] == 100
    assert doc_json["total_pages"] == 24
    assert doc_json["chunk_count"] >= 20
    assert len(doc_json["toc"]) == 4

    # 4. Verify book reader endpoints
    chunks_res = client.get(f"/api/v1/documents/{doc_id}/chunks?page=10", headers=headers)
    assert chunks_res.status_code == 200
    assert chunks_res.json()["total_pages"] == 24
    assert len(chunks_res.json()["chunks"]) > 0

    file_res = client.get(f"/api/v1/documents/{doc_id}/file", headers=headers)
    assert file_res.status_code == 200
    assert file_res.headers["content-type"] == "application/pdf"

    # 5. Verify adaptive topic discovery and reclustering
    topics_res = client.get(f"/api/v1/courses/{course_id}/topics", headers=headers)
    assert topics_res.status_code == 200
    topics = topics_res.json()
    assert len(topics) >= 4
    assert all(t["chunk_count"] > 0 for t in topics)

    recluster_res = client.post(
        f"/api/v1/courses/{course_id}/topics/recluster",
        json={"n_clusters": 4},
        headers=headers,
    )
    assert recluster_res.status_code == 200
    assert recluster_res.json()["n_clusters"] == 4
    topics = recluster_res.json()["topics"]

    related_res = client.get(f"/api/v1/topics/{topics[0]['id']}/related-content", headers=headers)
    assert related_res.status_code == 200
    assert len(related_res.json()["representative_chunks"]) > 0

    # 6. Verify search returns relevant grounded passages with page numbers
    search_res = client.post(f"/api/v1/courses/{course_id}/search", json={
        "query": "Translation Lookaside Buffer virtual address",
        "retrieval_method": "hybrid",
        "top_k": 5,
    }, headers=headers)
    assert search_res.status_code == 200
    hits = search_res.json()["results"]
    assert len(hits) > 0
    assert any("Translation Lookaside Buffer" in h["passage"] for h in hits)
    assert all(h["page_number"] is not None for h in hits)

    # Zero-match lexical search returns empty honestly
    miss_res = client.post(f"/api/v1/courses/{course_id}/search", json={
        "query": "xyzzyquuxnonexistenttoken",
        "retrieval_method": "tfidf",
        "top_k": 5,
    }, headers=headers)
    assert miss_res.status_code == 200
    assert miss_res.json()["total_results"] == 0

    # 7. Verify book-grounded quizzes were generated and can be played end-to-end
    quiz_bank = client.get(f"/api/v1/courses/{course_id}/quizzes", headers=headers)
    assert quiz_bank.status_code == 200
    assert len(quiz_bank.json()) >= 6

    session_res = client.post(f"/api/v1/courses/{course_id}/quizzes/sessions", json={
        "question_count": 5,
    }, headers=headers)
    assert session_res.status_code == 201
    session_data = session_res.json()
    assert session_data["total_questions"] >= 3

    for q in session_data["questions"]:
        ans_res = client.post(f"/api/v1/quiz-sessions/{session_data['session_id']}/answers", json={
            "question_id": q["id"],
            "selected_option_index": 0,
        }, headers=headers)
        assert ans_res.status_code == 200
        assert "updated_mastery_probability" in ans_res.json()

    submit_res = client.post(f"/api/v1/quiz-sessions/{session_data['session_id']}/submit", headers=headers)
    assert submit_res.status_code == 200

    history_res = client.get(f"/api/v1/courses/{course_id}/quiz-history", headers=headers)
    assert history_res.status_code == 200
    assert len(history_res.json()) == 1
    assert history_res.json()[0]["is_completed"] is True

    # 8. Verify progress & personalized recommendations reflect quiz attempts
    prog_res = client.get(f"/api/v1/courses/{course_id}/progress", headers=headers)
    assert prog_res.status_code == 200
    assert prog_res.json()["total_questions_answered"] == len(session_data["questions"])

    rec_res = client.get(f"/api/v1/courses/{course_id}/recommendations", headers=headers)
    assert rec_res.status_code == 200
    assert rec_res.json()["is_cold_start"] is False
    assert rec_res.json()["recommendation_mode"] == "personalised-learner"
    assert len(rec_res.json()["recommendations"]) >= 4

    # 9. Verify cleanup deletes file cleanly
    del_doc = client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
    assert del_doc.status_code == 204
