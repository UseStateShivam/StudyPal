"""Topics API router: list topics, get topic details, update labels, inspect related content, and recluster."""

from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models import Topic, DocumentChunk, Document, Course, User, QuizQuestion
from app.schemas import (
    TopicOut,
    TopicUpdate,
    TopicRelatedContentOut,
    DocumentChunkOut,
    ReclusterRequest,
    ReclusterResult,
)
from app.dependencies import get_current_user, get_user_course
from app.core.exceptions import EntityNotFoundException, ForbiddenCourseAccessException
from app.services.course_indexing import sync_course_topics_and_quizzes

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

    return TopicOut(
        id=topic.id,
        course_id=topic.course_id,
        cluster_index=topic.cluster_index,
        label=topic.label,
        is_custom_label=topic.is_custom_label,
        keywords=topic.keywords,
        summary=topic.summary,
        chunk_count=chunk_count,
        page_start=page_start,
        page_end=page_end,
        question_count=question_count,
        created_at=topic.created_at,
    )


@router.get("/courses/{course_id}/topics", response_model=List[TopicOut])
def list_topics(
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """List all discovered topics for a course."""
    topics = db.query(Topic).filter(Topic.course_id == course.id).order_by(Topic.cluster_index.asc()).all()
    return [_enrich_topic_out(t, db) for t in topics]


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
        replace_extracted_quizzes=True,
    )
    topics = db.query(Topic).filter(Topic.course_id == course.id).order_by(Topic.cluster_index.asc()).all()
    return ReclusterResult(
        course_id=course.id,
        status=res.get("status", "success"),
        n_clusters=res.get("n_clusters", len(topics)),
        silhouette_score=round(float(res.get("silhouette_score", 0.0)), 4),
        topics=[_enrich_topic_out(t, db) for t in topics],
    )


@router.get("/topics/{topic_id}", response_model=TopicOut)
def get_topic(
    topic_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get topic details."""
    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    if not topic:
        raise EntityNotFoundException("Topic", topic_id)
    course = db.query(Course).filter(Course.id == topic.course_id, Course.owner_id == current_user.id).first()
    if not course:
        raise ForbiddenCourseAccessException(topic.course_id)
    return _enrich_topic_out(topic, db)


@router.patch("/topics/{topic_id}", response_model=TopicOut)
def update_topic_label(
    topic_id: str,
    topic_in: TopicUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Allow student to customize a topic label without altering cluster assignments."""
    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    if not topic:
        raise EntityNotFoundException("Topic", topic_id)
    course = db.query(Course).filter(Course.id == topic.course_id, Course.owner_id == current_user.id).first()
    if not course:
        raise ForbiddenCourseAccessException(topic.course_id)

    topic.label = topic_in.label
    topic.is_custom_label = True
    db.commit()
    db.refresh(topic)
    return _enrich_topic_out(topic, db)


@router.get("/topics/{topic_id}/related-content", response_model=TopicRelatedContentOut)
def get_topic_related_content(
    topic_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve representative chunks evenly distributed across book pages and source documents for this topic."""
    topic = db.query(Topic).filter(Topic.id == topic_id).first()
    if not topic:
        raise EntityNotFoundException("Topic", topic_id)
    course = db.query(Course).filter(Course.id == topic.course_id, Course.owner_id == current_user.id).first()
    if not course:
        raise ForbiddenCourseAccessException(topic.course_id)

    all_chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.topic_id == topic.id)
        .order_by(DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
        .all()
    )

    if len(all_chunks) > 10:
        step = max(1, len(all_chunks) // 10)
        sampled = all_chunks[::step][:10]
    else:
        sampled = all_chunks

    doc_ids = list({c.document_id for c in all_chunks})
    docs = db.query(Document).filter(Document.id.in_(doc_ids)).all() if doc_ids else []
    doc_names = [d.original_filename for d in docs]

    chunk_outs = [
        DocumentChunkOut(
            id=c.id,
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
        representative_chunks=chunk_outs,
        contributing_documents=doc_names,
    )
