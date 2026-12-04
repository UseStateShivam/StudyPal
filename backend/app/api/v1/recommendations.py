"""Recommendations API router: ranked personalised revision plans linked directly to course notes."""

from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models import Course, Topic, LearnerTopicState, DocumentChunk, Document, QuizAttempt, User
from app.schemas import RecommendationResponse, RecommendationItem, SearchResultItem
from app.dependencies import get_user_course, get_explicit_authenticated_user
from app.ml.recommender.engine import recommendation_engine
from app.ml.learner.weakness_predictor import WeaknessPredictor, extract_attempt_features
from app.config import settings

router = APIRouter(tags=["Recommendations"])


@router.get("/courses/{course_id}/recommendations", response_model=RecommendationResponse)
def get_study_recommendations(
    course: Course = Depends(get_user_course),
    explicit_user: Optional[User] = Depends(get_explicit_authenticated_user),
    db: Session = Depends(get_db),
):
    """
    Generate ranked revision suggestions for a course.
    Combines BKT mastery, leak-free weakness classifier predictions, and practice recency.
    """
    topics = db.query(Topic).filter(Topic.course_id == course.id).order_by(Topic.cluster_index.asc()).all()
    if not topics:
        return RecommendationResponse(
            course_id=course.id,
            is_cold_start=True,
            recommendation_mode="content-based",
            weakness_model_status="fallback_insufficient_training_history",
            recommendations=[],
        )

    state_q = db.query(LearnerTopicState).filter(LearnerTopicState.course_id == course.id)
    attempt_q = db.query(QuizAttempt).filter(QuizAttempt.course_id == course.id)
    if explicit_user is not None:
        state_q = state_q.filter(LearnerTopicState.user_id == explicit_user.id)
        attempt_q = attempt_q.filter(QuizAttempt.user_id == explicit_user.id)

    states = state_q.order_by(LearnerTopicState.updated_at.asc()).all()
    state_map = {
        s.topic_id: {
            "mastery_probability": s.mastery_probability,
            "last_practiced_at": s.last_practiced_at,
            "total_attempts": s.total_attempts,
            "recent_incorrect_count": s.recent_incorrect_count,
            "current_streak": s.current_streak,
        }
        for s in states
    }

    all_attempts = attempt_q.order_by(QuizAttempt.attempted_at.asc()).all()

    is_cold_start = (len(all_attempts) == 0)

    # Fit ephemeral weakness predictor strictly on real student history if >= MIN_SAMPLES_FOR_TRAINING
    predictor = WeaknessPredictor()
    attempt_dicts = [
        {
            "topic_id": a.topic_id,
            "is_correct": a.is_correct,
            "attempted_at_ts": a.attempted_at.timestamp() if a.attempted_at else 0.0,
        }
        for a in all_attempts
    ]
    weakness_status = predictor.fit_from_real_attempts(attempt_dicts)

    weakness_predictions: Dict[str, Any] = {}
    for t in topics:
        topic_attempts = [
            {"is_correct": a["is_correct"], "attempted_at_ts": a["attempted_at_ts"]}
            for a in attempt_dicts if a["topic_id"] == t.id
        ]
        topic_state = state_map.get(t.id)
        current_m = topic_state["mastery_probability"] if topic_state else settings.BKT_P_L0
        features = extract_attempt_features(topic_attempts, current_mastery=current_m)
        prob, explanation = predictor.predict_weakness_prob(features)
        weakness_predictions[t.id] = (prob, explanation)

    topic_dicts = [{"id": t.id, "label": t.label} for t in topics]
    ranked = recommendation_engine.rank_revision_topics(
        topics=topic_dicts,
        learner_states=state_map,
        weakness_predictions=weakness_predictions,
    )

    docs = db.query(Document).filter(Document.course_id == course.id).all()
    doc_map = {d.id: d.original_filename for d in docs}

    recommendation_items: List[RecommendationItem] = []
    for item in ranked:
        t_id = item["topic_id"]
        topic_chunks = (
            db.query(DocumentChunk)
            .filter(DocumentChunk.topic_id == t_id)
            .order_by(DocumentChunk.page_number.asc(), DocumentChunk.chunk_index.asc())
            .all()
        )
        # Sample up to 3 chunks spread evenly across pages rather than only page 1
        if len(topic_chunks) > 3:
            step = max(1, len(topic_chunks) // 3)
            picked = topic_chunks[::step][:3]
        else:
            picked = topic_chunks

        passages = [
            SearchResultItem(
                chunk_id=c.id,
                document_id=c.document_id,
                document_title=doc_map.get(c.document_id, "Course Document"),
                passage=c.text_content[:320] + ("..." if len(c.text_content) > 320 else ""),
                page_number=c.page_number,
                similarity_score=1.0,
                retrieval_method="topic_membership",
                topic_label=item["topic_label"],
            )
            for c in picked
        ]

        recommendation_items.append(
            RecommendationItem(
                topic_id=item["topic_id"],
                topic_label=item["topic_label"],
                priority_rank=item["priority_rank"],
                revision_score=item["revision_score"],
                mastery_probability=item["mastery_probability"],
                weakness_probability=item["weakness_probability"],
                has_attempted_quizzes=item["has_attempted_quizzes"],
                primary_reason=item["primary_reason"],
                recommended_action=item["recommended_action"],
                suggested_passages=passages,
                contributing_scores=item["contributing_scores"],
            )
        )

    return RecommendationResponse(
        course_id=course.id,
        is_cold_start=is_cold_start,
        recommendation_mode="content-based" if is_cold_start else "personalised-learner",
        weakness_model_status=weakness_status,
        recommendations=recommendation_items,
    )
