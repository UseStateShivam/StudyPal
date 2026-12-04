"""Quizzes API router: sessions, book-grounded question generation, answer submissions, history, and BKT updates."""

import json
import random
from datetime import datetime, timezone
from typing import List, Dict, Optional
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models import (
    Course,
    QuizQuestion,
    QuizSession,
    QuizAttempt,
    LearnerTopicState,
    DocumentChunk,
    Document,
    User,
    Topic,
)
from app.schemas import (
    QuizQuestionOut,
    QuizGenerateRequest,
    QuizGenerateResult,
    QuizSessionCreate,
    QuizSessionOut,
    QuizAnswerSubmit,
    QuizAnswerResult,
    QuizSessionCompleteResult,
    QuizHistoryItem,
)
from app.dependencies import get_current_user, get_user_course, get_explicit_authenticated_user
from app.core.exceptions import EntityNotFoundException, StudyPalException
from app.ml.learner.bkt import bkt_engine
from app.services.course_indexing import generate_questions_for_course, sync_course_topics_and_quizzes

router = APIRouter(tags=["Quizzes"])


def _to_question_out(q: QuizQuestion, topic_map: Dict[str, str]) -> QuizQuestionOut:
    try:
        opts = json.loads(q.options_json)
    except Exception:
        opts = []
    return QuizQuestionOut(
        id=q.id,
        topic_id=q.topic_id,
        topic_label=topic_map.get(q.topic_id),
        question_text=q.question_text,
        options=opts,
        difficulty=q.difficulty,
        provenance=q.provenance,
    )


@router.get("/courses/{course_id}/quizzes", response_model=List[QuizQuestionOut])
def list_course_quiz_questions(
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """List available quiz questions for this course without exposing correct answers."""
    questions = db.query(QuizQuestion).filter(
        QuizQuestion.course_id == course.id,
        QuizQuestion.is_active == True,
    ).all()
    topics = db.query(Topic).filter(Topic.course_id == course.id).all()
    topic_map = {t.id: t.label for t in topics}
    return [_to_question_out(q, topic_map) for q in questions]


@router.post("/courses/{course_id}/quizzes/generate", response_model=QuizGenerateResult)
def generate_course_quizzes(
    req: QuizGenerateRequest,
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """Generate book-grounded MCQs from uploaded documents for this course or a selected topic."""
    has_chunks = db.query(DocumentChunk.id).filter(DocumentChunk.course_id == course.id).first() is not None
    if not has_chunks:
        raise StudyPalException(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="NO_INDEXED_CONTENT",
            message="Upload and process at least one PDF or text document before generating quiz questions.",
        )

    has_topics = db.query(Topic.id).filter(Topic.course_id == course.id).first() is not None
    if not has_topics:
        sync_course_topics_and_quizzes(db, course.id)

    res = generate_questions_for_course(
        db=db,
        course_id=course.id,
        topic_id=req.topic_id,
        questions_per_topic=req.questions_per_topic,
        replace_extracted=req.replace_extracted,
    )
    # Finalize any course documents whose chunk extraction & topic clustering are complete
    pending_docs = (
        db.query(Document)
        .filter(
            Document.course_id == course.id,
            Document.processing_status == "processing",
            Document.chunk_count > 0,
        )
        .all()
    )
    if pending_docs:
        now_ts = datetime.now(timezone.utc)
        for pd in pending_docs:
            pd.processing_status = "completed"
            pd.processing_stage = "Ready"
            pd.progress_pct = 100
            pd.error_message = None
            pd.completed_at = now_ts
        db.commit()

    return QuizGenerateResult(
        course_id=course.id,
        generated_count=res["generated_count"],
        total_active_questions=res["total_active_questions"],
        topics_covered=res["topics_covered"],
    )


@router.post("/courses/{course_id}/quizzes/sessions", response_model=QuizSessionOut, status_code=status.HTTP_201_CREATED)
def start_quiz_session(
    session_in: QuizSessionCreate,
    course: Course = Depends(get_user_course),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Initiate a new quiz practice session.
    Automatically generates book-grounded questions if the course has indexed content but no questions yet.
    """
    query = db.query(QuizQuestion).filter(
        QuizQuestion.course_id == course.id,
        QuizQuestion.is_active == True,
    )
    if session_in.topic_id:
        query = query.filter(QuizQuestion.topic_id == session_in.topic_id)

    available = query.all()
    if not available:
        has_chunks = db.query(DocumentChunk.id).filter(DocumentChunk.course_id == course.id).first() is not None
        if has_chunks:
            has_topics = db.query(Topic.id).filter(Topic.course_id == course.id).first() is not None
            if not has_topics:
                sync_course_topics_and_quizzes(db, course.id)
            else:
                generate_questions_for_course(
                    db=db,
                    course_id=course.id,
                    topic_id=session_in.topic_id,
                    questions_per_topic=max(6, session_in.question_count),
                )
            available = query.all()

    if not available:
        raise StudyPalException(
            status_code=status.HTTP_404_NOT_FOUND,
            code="NO_QUIZ_QUESTIONS",
            message="No quiz questions available yet. Upload and finish processing a PDF book or lecture notes first.",
        )

    sample_size = min(len(available), session_in.question_count)
    selected_questions = random.sample(available, sample_size)
    q_ids = [q.id for q in selected_questions]

    new_session = QuizSession(
        user_id=current_user.id,
        course_id=course.id,
        topic_id=session_in.topic_id,
        is_completed=False,
        total_questions=len(q_ids),
        correct_answers=0,
        question_ids_json=json.dumps(q_ids),
    )
    db.add(new_session)
    db.commit()
    db.refresh(new_session)

    topics = db.query(Topic).filter(Topic.course_id == course.id).all()
    topic_map = {t.id: t.label for t in topics}
    q_outs = [_to_question_out(q, topic_map) for q in selected_questions]

    return QuizSessionOut(
        session_id=new_session.id,
        course_id=course.id,
        topic_id=new_session.topic_id,
        total_questions=len(q_outs),
        questions=q_outs,
    )


@router.get("/courses/{course_id}/quiz-history", response_model=List[QuizHistoryItem])
def get_quiz_history(
    course: Course = Depends(get_user_course),
    explicit_user: Optional[User] = Depends(get_explicit_authenticated_user),
    db: Session = Depends(get_db),
):
    """Retrieve completed and active quiz sessions in this course."""
    query = db.query(QuizSession).filter(QuizSession.course_id == course.id)
    if explicit_user is not None:
        query = query.filter(QuizSession.user_id == explicit_user.id)
    sessions = query.order_by(QuizSession.started_at.desc()).limit(25).all()
    topics = db.query(Topic).filter(Topic.course_id == course.id).all()
    topic_map = {t.id: t.label for t in topics}

    items: List[QuizHistoryItem] = []
    for s in sessions:
        pct = (s.correct_answers / s.total_questions * 100.0) if s.total_questions > 0 else 0.0
        items.append(
            QuizHistoryItem(
                session_id=s.id,
                topic_id=s.topic_id,
                topic_label=topic_map.get(s.topic_id, "Mixed Course Topics") if s.topic_id else "Mixed Course Topics",
                total_questions=s.total_questions,
                correct_answers=s.correct_answers,
                score_percentage=round(pct, 1),
                is_completed=s.is_completed,
                started_at=s.started_at,
                completed_at=s.completed_at,
            )
        )
    return items


@router.get("/quiz-sessions/{session_id}", response_model=QuizSessionOut)
def get_quiz_session(
    session_id: str,
    db: Session = Depends(get_db),
):
    """Retrieve questions for a quiz session without exposing answers."""
    session = db.query(QuizSession).filter(QuizSession.id == session_id).first()
    if not session:
        raise EntityNotFoundException("QuizSession", session_id)

    try:
        q_ids = json.loads(session.question_ids_json)
    except Exception:
        q_ids = []

    questions = db.query(QuizQuestion).filter(QuizQuestion.id.in_(q_ids)).all() if q_ids else []
    q_by_id = {q.id: q for q in questions}
    ordered_questions = [q_by_id[qid] for qid in q_ids if qid in q_by_id]

    topics = db.query(Topic).filter(Topic.course_id == session.course_id).all()
    topic_map = {t.id: t.label for t in topics}

    return QuizSessionOut(
        session_id=session.id,
        course_id=session.course_id,
        topic_id=session.topic_id,
        total_questions=len(ordered_questions),
        questions=[_to_question_out(q, topic_map) for q in ordered_questions],
    )


@router.post("/quiz-sessions/{session_id}/answers", response_model=QuizAnswerResult)
def submit_quiz_answer(
    session_id: str,
    answer_in: QuizAnswerSubmit,
    db: Session = Depends(get_db),
):
    """
    Submit an answer for a question within an active quiz session.
    Server evaluates correctness, records immutable attempt, and dynamically updates Bayesian Knowledge Tracing.
    """
    session = db.query(QuizSession).filter(QuizSession.id == session_id).first()
    if not session:
        raise EntityNotFoundException("QuizSession", session_id)

    question = db.query(QuizQuestion).filter(
        QuizQuestion.id == answer_in.question_id,
        QuizQuestion.course_id == session.course_id,
    ).first()
    if not question:
        raise EntityNotFoundException("QuizQuestion", answer_in.question_id)

    existing_attempt = db.query(QuizAttempt).filter(
        QuizAttempt.session_id == session.id,
        QuizAttempt.question_id == question.id,
    ).first()
    if existing_attempt:
        raise StudyPalException(
            status_code=status.HTTP_409_CONFLICT,
            code="QUESTION_ALREADY_ANSWERED",
            message="This question has already been answered in the current quiz session.",
        )

    is_correct = (answer_in.selected_option_index == question.correct_option_index)
    active_user_id = session.user_id

    attempt = QuizAttempt(
        user_id=active_user_id,
        course_id=session.course_id,
        session_id=session.id,
        question_id=question.id,
        topic_id=question.topic_id,
        selected_option_index=answer_in.selected_option_index,
        is_correct=is_correct,
        response_time_ms=answer_in.response_time_ms,
    )
    db.add(attempt)

    if is_correct:
        session.correct_answers += 1

    state = db.query(LearnerTopicState).filter(
        LearnerTopicState.user_id == active_user_id,
        LearnerTopicState.course_id == session.course_id,
        LearnerTopicState.topic_id == question.topic_id,
    ).first()

    now = datetime.now(timezone.utc)
    if not state:
        state = LearnerTopicState(
            user_id=active_user_id,
            course_id=session.course_id,
            topic_id=question.topic_id,
            mastery_probability=bkt_engine.p_l0,
            total_attempts=0,
            correct_attempts=0,
            recent_incorrect_count=0,
            current_streak=0,
            last_practiced_at=now,
            history_json="[]",
        )
        db.add(state)
        db.flush()

    prior_m = state.mastery_probability
    next_m = bkt_engine.compute_next_mastery(prior_m, is_correct)
    state.mastery_probability = next_m
    state.total_attempts += 1
    if is_correct:
        state.correct_attempts += 1
        state.recent_incorrect_count = max(0, state.recent_incorrect_count - 1)
        state.current_streak = state.current_streak + 1 if state.current_streak >= 0 else 1
    else:
        state.recent_incorrect_count += 1
        state.current_streak = state.current_streak - 1 if state.current_streak <= 0 else -1

    state.last_practiced_at = now

    try:
        history = json.loads(state.history_json)
    except Exception:
        history = []
    history.append({
        "timestamp": now.isoformat(),
        "is_correct": is_correct,
        "mastery": round(next_m, 4),
    })
    state.history_json = json.dumps(history[-50:])

    db.commit()

    feedback = "Correct!" if is_correct else "Incorrect — review the source citation below."
    return QuizAnswerResult(
        question_id=question.id,
        selected_option_index=answer_in.selected_option_index,
        correct_option_index=question.correct_option_index,
        is_correct=is_correct,
        explanation=question.explanation,
        updated_mastery_probability=round(next_m, 4),
        feedback=feedback,
    )


@router.post("/quiz-sessions/{session_id}/submit", response_model=QuizSessionCompleteResult)
def complete_quiz_session(
    session_id: str,
    db: Session = Depends(get_db),
):
    """Finalize a quiz session and return score summary and updated mastery levels."""
    session = db.query(QuizSession).filter(QuizSession.id == session_id).first()
    if not session:
        raise EntityNotFoundException("QuizSession", session_id)

    session.is_completed = True
    session.completed_at = datetime.now(timezone.utc)
    db.commit()

    score_pct = (session.correct_answers / session.total_questions * 100.0) if session.total_questions > 0 else 0.0

    states = db.query(LearnerTopicState).filter(
        LearnerTopicState.user_id == session.user_id,
        LearnerTopicState.course_id == session.course_id,
    ).all()
    topic_map = {s.topic_id: round(s.mastery_probability, 4) for s in states}

    return QuizSessionCompleteResult(
        session_id=session.id,
        total_questions=session.total_questions,
        correct_answers=session.correct_answers,
        score_percentage=round(score_pct, 2),
        topic_mastery_updates=topic_map,
    )
