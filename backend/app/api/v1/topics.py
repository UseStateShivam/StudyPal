"""Topics API router: list topics, get rich topic details, update labels, inspect structured content, and recluster."""

from typing import List, Dict, Any
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session, defer
from app.db.session import get_db
from app.db.models import Topic, DocumentChunk, Document, Course, QuizQuestion
from app.schemas import (
    TopicOut,
    TopicUpdate,
    TopicRelatedContentOut,
    TopicKeyPoint,
    TopicDocumentContribution,
    DocumentChunkOut,
    ReclusterRequest,
    ReclusterResult,
)
from app.dependencies import get_user_course
from app.core.exceptions import EntityNotFoundException
from app.services.course_indexing import sync_course_topics_and_quizzes
from app.ml.content.clustering import extract_topic_summary, extract_topic_key_points

router = APIRouter(tags=["Topics"])


def _enrich_topic_out(topic: Topic, db: Session) -> TopicOut:
    stats = (
        db.query(
            func.count(DocumentChunk.id),
            func.min(DocumentChunk.page_number),
            func.max(DocumentChunk.page_number),
        )
        .filter(DocumentChunk.topic_id == topic.id)
        .first()
    )
    chunk_count = int(stats[0] or 0) if stats else 0
    page_start = stats[1] if stats else None
    page_end = stats[2] if stats else None
    question_count = db.query(QuizQuestion).filter(
        QuizQuestion.topic_id == topic.id,
        QuizQuestion.is_active == True,
    ).count()

    summary = topic.summary
    if not summary and chunk_count > 0:
        sample_chunks = (
            db.query(DocumentChunk)
            .options(defer(DocumentChunk.embedding_vector))
            .filter(DocumentChunk.topic_id == topic.id)
            .order_by(DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
            .limit(6)
            .all()
        )
        kw_list = [k.strip() for k in (topic.keywords or "").split(",") if k.strip()]
        summary = extract_topic_summary(
            [{"text_content": c.text_content} for c in sample_chunks],
            keywords=kw_list,
        )

    return TopicOut(
        id=topic.id,
        course_id=topic.course_id,
        cluster_index=topic.cluster_index,
        label=topic.label,
        is_custom_label=topic.is_custom_label,
        keywords=topic.keywords,
        summary=summary,
        chunk_count=chunk_count,
        page_start=page_start,
        page_end=page_end,
        question_count=question_count,
        created_at=topic.created_at,
    )


def _enrich_topics_batch(topics: List[Topic], course_id: str, db: Session) -> List[TopicOut]:
    if not topics:
        return []
    chunk_stats = {
        row[0]: (int(row[1] or 0), row[2], row[3])
        for row in (
            db.query(
                DocumentChunk.topic_id,
                func.count(DocumentChunk.id),
                func.min(DocumentChunk.page_number),
                func.max(DocumentChunk.page_number),
            )
            .filter(DocumentChunk.course_id == course_id, DocumentChunk.topic_id.isnot(None))
            .group_by(DocumentChunk.topic_id)
            .all()
        )
    }
    q_counts = {
        row[0]: int(row[1] or 0)
        for row in (
            db.query(QuizQuestion.topic_id, func.count(QuizQuestion.id))
            .filter(QuizQuestion.course_id == course_id, QuizQuestion.is_active == True)
            .group_by(QuizQuestion.topic_id)
            .all()
        )
    }
    results: List[TopicOut] = []
    for topic in topics:
        chunk_count, page_start, page_end = chunk_stats.get(topic.id, (0, None, None))
        summary = topic.summary
        if not summary and chunk_count > 0:
            sample_chunks = (
                db.query(DocumentChunk)
                .options(defer(DocumentChunk.embedding_vector))
                .filter(DocumentChunk.topic_id == topic.id)
                .order_by(DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
                .limit(6)
                .all()
            )
            kw_list = [k.strip() for k in (topic.keywords or "").split(",") if k.strip()]
            summary = extract_topic_summary(
                [{"text_content": c.text_content} for c in sample_chunks],
                keywords=kw_list,
            )
        results.append(
            TopicOut(
                id=topic.id,
                course_id=topic.course_id,
                cluster_index=topic.cluster_index,
                label=topic.label,
                is_custom_label=topic.is_custom_label,
                keywords=topic.keywords,
                summary=summary,
                chunk_count=chunk_count,
                page_start=page_start,
                page_end=page_end,
                question_count=q_counts.get(topic.id, 0),
                created_at=topic.created_at,
            )
        )
    return results


@router.get("/courses/{course_id}/topics", response_model=List[TopicOut])
def list_topics(
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """List all discovered topics for a course."""
    topics = db.query(Topic).filter(Topic.course_id == course.id).order_by(Topic.cluster_index.asc()).all()
    return _enrich_topics_batch(topics, course.id, db)


@router.post("/courses/{course_id}/topics/recluster", response_model=ReclusterResult)
def recluster_course_topics(
    req: ReclusterRequest,
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """Re-run K-Means++ topic discovery across all indexed chunks (optionally specifying K) and refresh extracted quizzes."""
    res = sync_course_topics_and_quizzes(
        db=db,
        course_id=course.id,
        n_clusters=req.n_clusters,
        replace_extracted_quizzes=req.generate_quizzes,
        skip_quizzes=not req.generate_quizzes,
    )
    topics = db.query(Topic).filter(Topic.course_id == course.id).order_by(Topic.cluster_index.asc()).all()
    return ReclusterResult(
        course_id=course.id,
        status=res.get("status", "success"),
        n_clusters=res.get("n_clusters", len(topics)),
        silhouette_score=round(float(res.get("silhouette_score", 0.0)), 4),
        topics=_enrich_topics_batch(topics, course.id, db),
    )


@router.get("/topics/{topic_id}", response_model=TopicOut)
def get_topic(
    topic_id: str,
    db: Session = Depends(get_db),
):
    """Get topic details."""
    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    if not topic:
        raise EntityNotFoundException("Topic", topic_id)
    return _enrich_topic_out(topic, db)


@router.patch("/topics/{topic_id}", response_model=TopicOut)
def update_topic_label(
    topic_id: str,
    topic_in: TopicUpdate,
    db: Session = Depends(get_db),
):
    """Allow student to customize a topic label without altering cluster assignments."""
    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    if not topic:
        raise EntityNotFoundException("Topic", topic_id)

    topic.label = topic_in.label
    topic.is_custom_label = True
    db.commit()
    db.refresh(topic)
    return _enrich_topic_out(topic, db)


@router.get("/topics/{topic_id}/related-content", response_model=TopicRelatedContentOut)
def get_topic_related_content(
    topic_id: str,
    db: Session = Depends(get_db),
):
    """Retrieve structured definition, key takeaways, per-document breakdown, and passages for this topic."""
    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    if not topic:
        raise EntityNotFoundException("Topic", topic_id)

    all_chunks = (
        db.query(DocumentChunk)
        .options(defer(DocumentChunk.embedding_vector))
        .filter(DocumentChunk.topic_id == topic.id)
        .order_by(DocumentChunk.document_id.asc(), DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
        .all()
    )

    doc_ids = list({c.document_id for c in all_chunks})
    docs = db.query(Document).filter(Document.id.in_(doc_ids)).all() if doc_ids else []
    doc_map = {d.id: d.original_filename for d in docs}
    doc_names = [doc_map[d_id] for d_id in doc_ids if d_id in doc_map]

    # Build per-document breakdown
    doc_stats: Dict[str, Dict[str, Any]] = {}
    for c in all_chunks:
        entry = doc_stats.setdefault(
            c.document_id,
            {
                "document_id": c.document_id,
                "document_title": doc_map.get(c.document_id, "Course Document"),
                "chunk_count": 0,
                "pages": [],
            },
        )
        entry["chunk_count"] += 1
        if c.page_number is not None:
            entry["pages"].append(c.page_number)

    document_breakdown = [
        TopicDocumentContribution(
            document_id=info["document_id"],
            document_title=info["document_title"],
            chunk_count=info["chunk_count"],
            page_start=min(info["pages"]) if info["pages"] else None,
            page_end=max(info["pages"]) if info["pages"] else None,
        )
        for info in doc_stats.values()
    ]

    # Sample up to 30 chunks across pages & documents so small/medium uploads show ALL content
    if len(all_chunks) > 30:
        step = max(1, len(all_chunks) // 30)
        sampled = all_chunks[::step][:30]
    else:
        sampled = all_chunks

    kw_list = [k.strip() for k in (topic.keywords or "").split(",") if k.strip()]
    chunk_payload_for_extract = [
        {
            "text_content": c.text_content,
            "document_id": c.document_id,
            "document_title": doc_map.get(c.document_id, "Course Document"),
            "page_number": c.page_number,
        }
        for c in all_chunks[:40]
    ]
    summary = topic.summary or extract_topic_summary(chunk_payload_for_extract, keywords=kw_list)
    raw_points = extract_topic_key_points(
        chunk_payload_for_extract,
        keywords=kw_list,
        max_points=5,
        exclude_summary=summary,
    )
    key_points = [TopicKeyPoint(**kp) for kp in raw_points]

    pages_all = [c.page_number for c in all_chunks if c.page_number is not None]
    question_count = db.query(QuizQuestion).filter(
        QuizQuestion.topic_id == topic.id,
        QuizQuestion.is_active == True,
    ).count()

    chunk_outs = [
        DocumentChunkOut(
            id=c.id,
            document_id=c.document_id,
            document_title=doc_map.get(c.document_id, "Course Document"),
            chunk_index=c.chunk_index,
            text_content=c.text_content,
            page_number=c.page_number,
            word_count=c.word_count,
            topic_id=c.topic_id,
        )
        for c in sampled
    ]

    return TopicRelatedContentOut(
        topic_id=topic.id,
        label=topic.label,
        summary=summary,
        keywords=kw_list,
        total_chunks=len(all_chunks),
        page_start=min(pages_all) if pages_all else None,
        page_end=max(pages_all) if pages_all else None,
        question_count=question_count,
        key_points=key_points,
        document_breakdown=document_breakdown,
        representative_chunks=chunk_outs,
        contributing_documents=doc_names,
    )
