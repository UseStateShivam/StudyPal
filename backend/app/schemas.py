"""Pydantic schemas for request validation and response serialisation."""

from datetime import datetime
from typing import List, Optional, Any, Dict
from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ==========================================
# Common / Auth Schemas
# ==========================================

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserRegister(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=100)
    display_name: str = Field(min_length=2, max_length=100)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    is_active: bool
    created_at: datetime


# ==========================================
# Course Schemas
# ==========================================

class CourseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None


class CourseUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    name: str
    description: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    document_count: Optional[int] = 0
    topic_count: Optional[int] = 0
    chunk_count: Optional[int] = 0
    question_count: Optional[int] = 0


# ==========================================
# Document Schemas
# ==========================================

class DocumentOutlineItem(BaseModel):
    level: int
    title: str
    page: int


class DocumentPresignRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=250)
    file_size_bytes: int = Field(ge=1)


class DocumentPresignResponse(BaseModel):
    direct_upload: bool
    signed_url: Optional[str] = None
    object_key: Optional[str] = None
    bucket: Optional[str] = None
    max_file_size_bytes: int


class DocumentFromStorageRequest(BaseModel):
    original_filename: str = Field(min_length=1, max_length=250)
    object_key: str = Field(min_length=1, max_length=500)
    bucket: Optional[str] = None
    file_size_bytes: int = Field(ge=1)
    defer_indexing: bool = False


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    course_id: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    processing_status: str
    processing_stage: Optional[str] = None
    progress_pct: int = 0
    error_message: Optional[str] = None
    total_pages: Optional[int] = None
    chunk_count: int
    toc: List[DocumentOutlineItem] = Field(default_factory=list)
    uploaded_at: datetime
    completed_at: Optional[datetime] = None


class DocumentStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    processing_status: str
    processing_stage: Optional[str] = None
    progress_pct: int = 0
    error_message: Optional[str] = None
    total_pages: Optional[int] = None
    chunk_count: int
    completed_at: Optional[datetime] = None


class DocumentChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: Optional[str] = None
    document_title: Optional[str] = None
    chunk_index: int
    text_content: str
    page_number: Optional[int] = None
    word_count: int
    topic_id: Optional[str] = None


class DocumentChunksPageOut(BaseModel):
    document_id: str
    original_filename: str
    total_pages: Optional[int] = None
    total_chunks: int
    offset: int
    limit: int
    toc: List[DocumentOutlineItem] = Field(default_factory=list)
    chunks: List[DocumentChunkOut]


# ==========================================
# Topic Schemas
# ==========================================

class TopicUpdate(BaseModel):
    label: str = Field(min_length=1, max_length=100)


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    course_id: str
    cluster_index: int
    label: str
    is_custom_label: bool
    keywords: Optional[str] = None
    summary: Optional[str] = None
    chunk_count: int
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    question_count: int = 0
    created_at: datetime


class TopicKeyPoint(BaseModel):
    text: str
    document_id: str
    document_title: str
    page_number: Optional[int] = None


class TopicDocumentContribution(BaseModel):
    document_id: str
    document_title: str
    chunk_count: int
    page_start: Optional[int] = None
    page_end: Optional[int] = None


class TopicRelatedContentOut(BaseModel):
    topic_id: str
    label: str
    summary: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)
    total_chunks: int = 0
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    question_count: int = 0
    key_points: List[TopicKeyPoint] = Field(default_factory=list)
    document_breakdown: List[TopicDocumentContribution] = Field(default_factory=list)
    representative_chunks: List[DocumentChunkOut]
    contributing_documents: List[str]


class ReclusterRequest(BaseModel):
    n_clusters: Optional[int] = Field(default=None, ge=2, le=20)
    generate_quizzes: bool = True


class ReclusterResult(BaseModel):
    course_id: str
    status: str
    n_clusters: int
    silhouette_score: float
    topics: List[TopicOut]


# ==========================================
# Search Schemas
# ==========================================

class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    retrieval_method: Optional[str] = "hybrid"  # "tfidf", "embedding", "hybrid"
    top_k: Optional[int] = Field(default=5, ge=1, le=20)
    document_id: Optional[str] = None
    topic_id: Optional[str] = None


class SearchResultItem(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    passage: str
    page_number: Optional[int] = None
    similarity_score: float
    retrieval_method: str
    topic_label: Optional[str] = None


class SearchResponse(BaseModel):
    query: str
    retrieval_method_used: str
    total_results: int
    results: List[SearchResultItem]


# ==========================================
# Quiz Schemas
# ==========================================

class QuizQuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    topic_id: str
    topic_label: Optional[str] = None
    question_text: str
    options: List[str]
    difficulty: str
    provenance: str


class QuizGenerateRequest(BaseModel):
    topic_id: Optional[str] = None
    questions_per_topic: int = Field(default=6, ge=2, le=20)
    replace_extracted: bool = False


class QuizGenerateResult(BaseModel):
    course_id: str
    generated_count: int
    total_active_questions: int
    topics_covered: int


class QuizSessionCreate(BaseModel):
    topic_id: Optional[str] = None  # None for mixed quiz
    question_count: int = Field(default=5, ge=1, le=20)


class QuizSessionOut(BaseModel):
    session_id: str
    course_id: str
    topic_id: Optional[str] = None
    total_questions: int
    questions: List[QuizQuestionOut]


class QuizAnswerSubmit(BaseModel):
    question_id: str
    selected_option_index: int = Field(ge=0, le=5)
    response_time_ms: Optional[int] = None


class QuizAnswerResult(BaseModel):
    question_id: str
    selected_option_index: int
    correct_option_index: int
    is_correct: bool
    explanation: Optional[str] = None
    updated_mastery_probability: float
    feedback: str


class QuizSessionCompleteResult(BaseModel):
    session_id: str
    total_questions: int
    correct_answers: int
    score_percentage: float
    topic_mastery_updates: Dict[str, float]


class QuizHistoryItem(BaseModel):
    session_id: str
    topic_id: Optional[str] = None
    topic_label: str
    total_questions: int
    correct_answers: int
    score_percentage: float
    is_completed: bool
    started_at: datetime
    completed_at: Optional[datetime] = None


# ==========================================
# Learner / Progress Schemas
# ==========================================

class LearnerTopicStateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    topic_id: str
    topic_label: str
    mastery_probability: float
    total_attempts: int
    correct_attempts: int
    last_practiced_at: Optional[datetime] = None
    weakness_probability: Optional[float] = None
    weakness_status: Optional[str] = None


class CourseProgressOverview(BaseModel):
    course_id: str
    overall_mastery: float
    total_quizzes_taken: int
    total_questions_answered: int
    overall_accuracy: float
    weakness_model_status: str = "fallback_insufficient_training_history"
    topics_state: List[LearnerTopicStateOut]
    mastery_timeline: List[Dict[str, Any]]


# ==========================================
# Recommendation Schemas
# ==========================================

class RecommendationItem(BaseModel):
    topic_id: str
    topic_label: str
    priority_rank: int
    revision_score: float
    mastery_probability: float
    weakness_probability: Optional[float] = None
    has_attempted_quizzes: bool
    primary_reason: str
    recommended_action: str
    suggested_passages: List[SearchResultItem]
    contributing_scores: Dict[str, float]


class RecommendationResponse(BaseModel):
    course_id: str
    is_cold_start: bool
    recommendation_mode: str  # "content-based" or "personalised-learner"
    weakness_model_status: str = "fallback_insufficient_training_history"
    recommendations: List[RecommendationItem]
