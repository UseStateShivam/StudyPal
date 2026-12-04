"""Courses API endpoints: create, list, read, update, and delete with ownership protection."""

from typing import List, Optional
from fastapi import APIRouter, Depends, status
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models import Course, User, Document, Topic, DocumentChunk, QuizQuestion
from app.schemas import CourseCreate, CourseUpdate, CourseOut
from app.dependencies import get_current_user, get_user_course, get_explicit_authenticated_user
from app.ml.content.retrieval import retrieval_engine

router = APIRouter(prefix="/courses", tags=["Courses"])


def _build_course_out(course: Course, db: Session) -> CourseOut:
    doc_count = db.query(Document).filter(Document.course_id == course.id).count()
    topic_count = db.query(Topic).filter(Topic.course_id == course.id).count()
    chunk_count = db.query(DocumentChunk).filter(DocumentChunk.course_id == course.id).count()
    question_count = db.query(QuizQuestion).filter(
        QuizQuestion.course_id == course.id,
        QuizQuestion.is_active == True,
    ).count()
    return CourseOut(
        id=course.id,
        owner_id=course.owner_id,
        name=course.name,
        description=course.description,
        created_at=course.created_at,
        updated_at=course.updated_at,
        document_count=doc_count,
        topic_count=topic_count,
        chunk_count=chunk_count,
        question_count=question_count,
    )


def _build_courses_out(courses: List[Course], db: Session) -> List[CourseOut]:
    if not courses:
        return []
    cids = [c.id for c in courses]
    doc_counts = dict(
        db.query(Document.course_id, func.count(Document.id))
        .filter(Document.course_id.in_(cids))
        .group_by(Document.course_id)
        .all()
    )
    topic_counts = dict(
        db.query(Topic.course_id, func.count(Topic.id))
        .filter(Topic.course_id.in_(cids))
        .group_by(Topic.course_id)
        .all()
    )
    chunk_counts = dict(
        db.query(DocumentChunk.course_id, func.count(DocumentChunk.id))
        .filter(DocumentChunk.course_id.in_(cids))
        .group_by(DocumentChunk.course_id)
        .all()
    )
    question_counts = dict(
        db.query(QuizQuestion.course_id, func.count(QuizQuestion.id))
        .filter(QuizQuestion.course_id.in_(cids), QuizQuestion.is_active == True)
        .group_by(QuizQuestion.course_id)
        .all()
    )
    return [
        CourseOut(
            id=c.id,
            owner_id=c.owner_id,
            name=c.name,
            description=c.description,
            created_at=c.created_at,
            updated_at=c.updated_at,
            document_count=int(doc_counts.get(c.id, 0)),
            topic_count=int(topic_counts.get(c.id, 0)),
            chunk_count=int(chunk_counts.get(c.id, 0)),
            question_count=int(question_counts.get(c.id, 0)),
        )
        for c in courses
    ]


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(
    course_in: CourseCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new course owned by the current student."""
    course = Course(
        owner_id=current_user.id,
        name=course_in.name,
        description=course_in.description,
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return _build_course_out(course, db)


@router.get("", response_model=List[CourseOut])
def list_courses(
    explicit_user: Optional[User] = Depends(get_explicit_authenticated_user),
    db: Session = Depends(get_db)
):
    """List courses (all workspace courses in open MVP mode, or user-scoped when an auth token is supplied)."""
    query = db.query(Course)
    if explicit_user is not None:
        query = query.filter(Course.owner_id == explicit_user.id)
    courses = query.order_by(Course.created_at.desc()).all()
    return _build_courses_out(courses, db)


@router.get("/{course_id}", response_model=CourseOut)
def get_course(
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db)
):
    """Retrieve course details by ID."""
    return _build_course_out(course, db)


@router.patch("/{course_id}", response_model=CourseOut)
def update_course(
    course_in: CourseUpdate,
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db)
):
    """Update course name or description."""
    if course_in.name is not None:
        course.name = course_in.name
    if course_in.description is not None:
        course.description = course_in.description

    db.commit()
    db.refresh(course)
    return _build_course_out(course, db)


@router.delete("/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db)
):
    """Delete a course and all associated documents, topics, quizzes, and learner state."""
    retrieval_engine.invalidate_course(course.id)
    db.delete(course)
    db.commit()
    return None
