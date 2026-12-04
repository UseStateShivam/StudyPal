"""Course-level indexing orchestration: TF-IDF fitting, topic clustering, and book-grounded quiz generation."""

import json
import threading
from typing import Dict, Any, Optional, List, Set
from sqlalchemy.orm import Session, defer
from app.db.models import Document, DocumentChunk, Topic, QuizQuestion, QuizAttempt
from app.ml.content.retrieval import retrieval_engine, get_embedding_model
from app.ml.content.clustering import topic_clusterer
from app.ml.content.quiz_generator import book_quiz_generator
from app.logging_config import logger

_locks_guard = threading.Lock()
_course_locks: Dict[str, threading.RLock] = {}


def get_course_lock(course_id: str) -> threading.RLock:
    """Return a reentrant lock scoped to a course so concurrent uploads never race on SQLite/topics."""
    with _locks_guard:
        lock = _course_locks.get(course_id)
        if lock is None:
            lock = threading.RLock()
            _course_locks[course_id] = lock
        return lock


def generate_questions_for_course(
    db: Session,
    course_id: str,
    topic_id: Optional[str] = None,
    questions_per_topic: int = 6,
    replace_extracted: bool = False,
) -> Dict[str, Any]:
    """
    Generate extractive book-grounded MCQ questions for topics in a course.
    Preserves curated questions and any questions already referenced by QuizAttempt records.
    """
    with get_course_lock(course_id):
        topics = db.query(Topic).filter(Topic.course_id == course_id).order_by(Topic.cluster_index.asc()).all()
        if not topics:
            return {"generated_count": 0, "total_active_questions": 0, "topics_covered": 0}

        if replace_extracted:
            q_filter = db.query(QuizQuestion).filter(
                QuizQuestion.course_id == course_id,
                QuizQuestion.provenance == "extracted",
            )
            if topic_id:
                q_filter = q_filter.filter(QuizQuestion.topic_id == topic_id)
            for q in q_filter.all():
                has_attempts = db.query(QuizAttempt.id).filter(QuizAttempt.question_id == q.id).first() is not None
                if has_attempts:
                    q.is_active = False
                else:
                    db.delete(q)
            db.flush()

        chunks = (
            db.query(DocumentChunk)
            .options(defer(DocumentChunk.embedding_vector))
            .filter(DocumentChunk.course_id == course_id)
            .order_by(DocumentChunk.document_id.asc(), DocumentChunk.chunk_index.asc())
            .all()
        )
        if not chunks:
            return {"generated_count": 0, "total_active_questions": 0, "topics_covered": 0}

        docs = db.query(Document).filter(Document.course_id == course_id).all()
        doc_titles = {d.id: d.original_filename for d in docs}

        chunks_by_topic: Dict[str, List[Dict[str, Any]]] = {}
        for c in chunks:
            if not c.topic_id:
                continue
            chunks_by_topic.setdefault(c.topic_id, []).append({
                "id": c.id,
                "document_id": c.document_id,
                "page_number": c.page_number,
                "text_content": c.text_content,
            })

        # If some chunks have no topic yet, map them to first topic
        if not chunks_by_topic and topics:
            first_tid = topics[0].id
            chunks_by_topic[first_tid] = [
                {
                    "id": c.id,
                    "document_id": c.document_id,
                    "page_number": c.page_number,
                    "text_content": c.text_content,
                }
                for c in chunks
            ]

        existing_active = db.query(QuizQuestion).filter(
            QuizQuestion.course_id == course_id,
            QuizQuestion.is_active == True,
        ).all()
        existing_texts: Set[str] = {q.question_text for q in existing_active}

        topic_dicts = [
            {"id": t.id, "label": t.label, "keywords": t.keywords or ""}
            for t in topics
        ]

        generated_items = book_quiz_generator.generate_for_course(
            topics=topic_dicts,
            chunks_by_topic=chunks_by_topic,
            doc_titles=doc_titles,
            questions_per_topic=questions_per_topic,
            existing_questions=existing_texts,
            target_topic_id=topic_id,
        )

        for item in generated_items:
            q_row = QuizQuestion(
                course_id=course_id,
                topic_id=item["topic_id"],
                question_text=item["question_text"],
                options_json=json.dumps(item["options"]),
                correct_option_index=item["correct_option_index"],
                explanation=item["explanation"],
                difficulty=item["difficulty"],
                provenance=item["provenance"],
                is_active=True,
            )
            db.add(q_row)

        db.commit()

        total_active = db.query(QuizQuestion).filter(
            QuizQuestion.course_id == course_id,
            QuizQuestion.is_active == True,
        ).count()
        covered = len({item["topic_id"] for item in generated_items})
        logger.info(f"Generated {len(generated_items)} book-grounded quiz questions for course {course_id} (total active: {total_active}).")
        return {
            "generated_count": len(generated_items),
            "total_active_questions": total_active,
            "topics_covered": covered,
        }


def sync_course_topics_and_quizzes(
    db: Session,
    course_id: str,
    n_clusters: Optional[int] = None,
    replace_extracted_quizzes: bool = False,
    skip_quizzes: bool = False,
) -> Dict[str, Any]:
    """
    Rebuild TF-IDF index, discover course topics via K-Means++, prune orphaned clusters,
    and ensure each topic has book-grounded quiz questions available.
    """
    with get_course_lock(course_id):
        use_dense = get_embedding_model() is not None
        chunk_query = db.query(DocumentChunk).filter(DocumentChunk.course_id == course_id)
        if not use_dense:
            chunk_query = chunk_query.options(defer(DocumentChunk.embedding_vector))
        all_course_chunks: List[DocumentChunk] = (
            chunk_query
            .order_by(DocumentChunk.document_id.asc(), DocumentChunk.chunk_index.asc())
            .all()
        )

        if not all_course_chunks:
            retrieval_engine.invalidate_course(course_id)
            for old_t in db.query(Topic).filter(Topic.course_id == course_id).all():
                has_attempts = db.query(QuizAttempt.id).filter(QuizAttempt.topic_id == old_t.id).first() is not None
                if not has_attempts:
                    db.delete(old_t)
                else:
                    old_t.chunk_count = 0
            db.commit()
            return {"status": "empty", "n_clusters": 0, "silhouette_score": 0.0, "topics": []}

        retrieval_engine.fit_tfidf(course_id, [c.text_content for c in all_course_chunks])

        docs = db.query(Document).filter(Document.course_id == course_id).all()
        doc_tocs: Dict[str, List[Dict[str, Any]]] = {}
        for d in docs:
            if d.toc_json:
                try:
                    parsed = json.loads(d.toc_json)
                    if isinstance(parsed, list) and parsed:
                        doc_tocs[d.id] = parsed
                except Exception:
                    pass

        chunk_dicts = [
            {
                "id": c.id,
                "document_id": c.document_id,
                "page_number": c.page_number,
                "text_content": c.text_content,
                "embedding_vector": c.embedding_vector if use_dense else None,
            }
            for c in all_course_chunks
        ]
        cluster_res = topic_clusterer.discover_topics(
            chunk_dicts,
            n_clusters=n_clusters,
            doc_tocs=doc_tocs if doc_tocs else None,
        )
        discovered_topics = cluster_res.get("topics", [])

        active_cluster_indices: Set[int] = set()
        for top_data in discovered_topics:
            c_idx = top_data["cluster_index"]
            active_cluster_indices.add(c_idx)

            existing_topic = db.query(Topic).filter(
                Topic.course_id == course_id,
                Topic.cluster_index == c_idx,
            ).first()

            if existing_topic:
                if not existing_topic.is_custom_label:
                    existing_topic.label = top_data["label"]
                existing_topic.keywords = top_data["keywords"]
                existing_topic.summary = top_data.get("summary")
                existing_topic.chunk_count = len(top_data["chunk_indices"])
                target_topic_id = existing_topic.id
            else:
                new_topic = Topic(
                    course_id=course_id,
                    cluster_index=c_idx,
                    label=top_data["label"],
                    keywords=top_data["keywords"],
                    summary=top_data.get("summary"),
                    chunk_count=len(top_data["chunk_indices"]),
                )
                db.add(new_topic)
                db.flush()
                target_topic_id = new_topic.id

            topic_chunk_ids = [all_course_chunks[chunk_idx].id for chunk_idx in top_data["chunk_indices"]]
            for b_start in range(0, len(topic_chunk_ids), 500):
                id_batch = topic_chunk_ids[b_start:b_start + 500]
                db.query(DocumentChunk).filter(DocumentChunk.id.in_(id_batch)).update(
                    {"topic_id": target_topic_id},
                    synchronize_session=False,
                )

        # Flush chunk->topic reassignments before deleting stale topics so ORM cascade never nullifies reassigned chunks
        db.flush()

        stale_topics = db.query(Topic).filter(Topic.course_id == course_id).all()
        for t in stale_topics:
            if t.cluster_index not in active_cluster_indices:
                has_attempts = db.query(QuizAttempt.id).filter(QuizAttempt.topic_id == t.id).first() is not None
                if not has_attempts:
                    db.expire(t, ["chunks"])
                    db.delete(t)
                else:
                    t.chunk_count = 0
                    for q in db.query(QuizQuestion).filter(QuizQuestion.topic_id == t.id, QuizQuestion.provenance == "extracted").all():
                        q.is_active = False

        db.commit()
        logger.info(f"Synchronized {len(discovered_topics)} topics for course {course_id} (silhouette={cluster_res.get('silhouette_score', 0.0):.3f}).")

        if skip_quizzes:
            processing_docs = db.query(Document).filter(
                Document.course_id == course_id,
                Document.processing_status == "processing",
                Document.chunk_count > 0,
            ).all()
            for pd in processing_docs:
                pd.processing_stage = "Topics discovered. Generating quizzes..."
                pd.progress_pct = max(pd.progress_pct or 0, 90)
            if processing_docs:
                db.commit()
            return cluster_res

        if replace_extracted_quizzes:
            generate_questions_for_course(db, course_id, questions_per_topic=6, replace_extracted=True)
        else:
            topics_in_db = db.query(Topic).filter(Topic.course_id == course_id).all()
            needs_generation = False
            for t in topics_in_db:
                if t.chunk_count <= 0:
                    continue
                q_count = db.query(QuizQuestion).filter(
                    QuizQuestion.topic_id == t.id,
                    QuizQuestion.is_active == True,
                ).count()
                if q_count < 3:
                    needs_generation = True
                    break
            if needs_generation:
                generate_questions_for_course(db, course_id, questions_per_topic=6, replace_extracted=False)

        return cluster_res
