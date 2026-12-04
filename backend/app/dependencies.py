"""FastAPI dependency injection for database session and open MVP workspace resolution."""

from typing import Optional
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models import User, Course
from app.core.security import decode_access_token, get_password_hash
from app.core.exceptions import EntityNotFoundException

# auto_error=False ensures requests without an Authorization header never fail with 401
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

DEFAULT_WORKSPACE_USER_ID = "00000000-0000-4000-8000-000000000001"
DEFAULT_WORKSPACE_EMAIL = "demo@studypal.edu"


def get_or_create_workspace_user(db: Session) -> User:
    """Return the default local workspace user, creating one if the database has no users yet."""
    user = db.query(User).filter(User.email == DEFAULT_WORKSPACE_EMAIL, User.is_active == True).first()
    if user:
        return user

    user = db.query(User).filter(User.is_active == True).order_by(User.created_at.asc()).first()
    if user:
        return user

    user = User(
        id=DEFAULT_WORKSPACE_USER_ID,
        email=DEFAULT_WORKSPACE_EMAIL,
        hashed_password=get_password_hash("StudyPalDemo2026!"),
        display_name="StudyPal Workspace",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_explicit_authenticated_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Resolve explicit bearer token if valid; otherwise return None without raising 401."""
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        return None
    user_id = payload["sub"]
    return db.query(User).filter(User.id == user_id, User.is_active == True).first()


def get_current_user(
    explicit_user: Optional[User] = Depends(get_explicit_authenticated_user),
    db: Session = Depends(get_db),
) -> User:
    """Return the authenticated user if a valid token was sent, or the open workspace user."""
    if explicit_user is not None:
        return explicit_user
    return get_or_create_workspace_user(db)


def get_user_course(
    course_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Course:
    """Resolve course by ID without obstructing MVP access with ownership errors."""
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        raise EntityNotFoundException("Course", course_id)
    return course
