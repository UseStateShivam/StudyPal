"""Documents API router: streaming upload, background book extraction, chunking, embedding, and reader access."""

import os
import uuid
import json
import hashlib
from datetime import datetime, timezone
from typing import List, Optional
from pathlib import Path
from fastapi import APIRouter, Depends, UploadFile, File, BackgroundTasks, Query, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, RedirectResponse
from sqlalchemy.orm import Session
from app.db.session import get_db, SessionLocal
from app.db.models import (
    Document,
    DocumentBlob,
    DocumentChunk,
    Course,
    Topic,
    generate_uuid,
    utc_now,
)
from app.schemas import (
    DocumentOut,
    DocumentStatusOut,
    DocumentChunkOut,
    DocumentChunksPageOut,
    DocumentOutlineItem,
    DocumentPresignRequest,
    DocumentPresignResponse,
    DocumentFromStorageRequest,
)
from app.dependencies import get_user_course
from app.config import settings
from app.logging_config import logger
from app.core.exceptions import (
    EntityNotFoundException,
    UnsupportedFileFormatException,
    StudyPalException,
)
from app.ml.ingestion.chunker import (
    extract_pdf_book,
    extract_text_from_txt,
    chunk_document,
    compute_sha256,
)
from app.ml.content.retrieval import retrieval_engine, get_embedding_model
from app.services.course_indexing import (
    sync_course_topics_and_quizzes,
    generate_questions_for_course,
    get_course_lock,
)
from app.services import supabase_storage

router = APIRouter(tags=["Documents"])


def _parse_toc(toc_json: Optional[str]) -> List[DocumentOutlineItem]:
    if not toc_json:
        return []
    try:
        raw = json.loads(toc_json)
        return [DocumentOutlineItem(**item) for item in raw if isinstance(item, dict) and "title" in item]
    except Exception:
        return []


def _to_document_out(doc: Document) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        course_id=doc.course_id,
        original_filename=doc.original_filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        processing_status=doc.processing_status,
        processing_stage=doc.processing_stage,
        progress_pct=doc.progress_pct or 0,
        error_message=doc.error_message,
        total_pages=doc.total_pages,
        chunk_count=doc.chunk_count,
        toc=_parse_toc(doc.toc_json),
        uploaded_at=doc.uploaded_at,
        completed_at=doc.completed_at,
    )


def _get_document_or_404(document_id: str, db: Session) -> Document:
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise EntityNotFoundException("Document", document_id)
    return doc


def _update_stage(db: Session, doc: Document, stage: str, progress_pct: int) -> None:
    doc.processing_stage = stage[:115]
    doc.progress_pct = max(0, min(100, int(progress_pct)))
    db.commit()


def process_document_pipeline(
    document_id: str,
    defer_indexing: bool = False,
    prefetched_path: Optional[Path] = None,
):
    """
    Worker function for whole-book extraction, chunking, optional embedding generation,
    topic clustering, and automatic book-grounded quiz generation.
    When defer_indexing=True, stops after saving chunks so serverless stages can cluster and
    generate quizzes in separate fast requests without hitting execution timeouts.
    """
    db_lookup: Session = SessionLocal()
    try:
        doc_info = db_lookup.query(Document.course_id).filter(Document.id == document_id).first()
        if not doc_info:
            logger.error(f"Worker cannot find document {document_id}")
            if prefetched_path and prefetched_path.exists():
                try:
                    prefetched_path.unlink()
                except Exception:
                    pass
            return
        course_id = doc_info[0]
    finally:
        db_lookup.close()

    with get_course_lock(course_id):
        db: Session = SessionLocal()
        temp_storage_to_cleanup: Optional[Path] = prefetched_path
        try:
            doc = db.query(Document).filter(Document.id == document_id).first()
            if not doc:
                logger.error(f"Worker cannot find document {document_id}")
                return

            doc.processing_status = "processing"
            doc.processing_stage = "Starting extraction..."
            doc.progress_pct = 5
            doc.error_message = None
            db.commit()

            if prefetched_path is not None and prefetched_path.exists():
                storage_path = prefetched_path
            else:
                sb_ref = supabase_storage.parse_storage_ref(doc.storage_identifier)
                if sb_ref:
                    bucket, obj_key = sb_ref
                    tmp_path = settings.get_upload_path() / f"tmp_{doc.id}.{doc.file_type}"
                    _update_stage(db, doc, "Fetching PDF from Supabase Storage...", 8)
                    supabase_storage.download_object_to_path(obj_key, tmp_path, bucket=bucket)
                    storage_path = tmp_path
                    temp_storage_to_cleanup = tmp_path
                else:
                    storage_path = Path(doc.storage_identifier)
                    if not storage_path.exists():
                        blob = db.query(DocumentBlob).filter(DocumentBlob.document_id == doc.id).first()
                        if blob and blob.content_bytes:
                            storage_path.parent.mkdir(parents=True, exist_ok=True)
                            storage_path.write_bytes(blob.content_bytes)
                        else:
                            doc.processing_status = "failed"
                            doc.processing_stage = "Failed"
                            doc.error_message = "Uploaded file was missing from local storage."
                            db.commit()
                            return

            # Throttle remote Postgres progress commits so large books never pay 50+ RTT commits
            is_remote_or_serverless = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV")) or not settings.get_database_url().startswith("sqlite")
            min_pct_step = 20 if is_remote_or_serverless else 8
            last_committed_pct = [doc.progress_pct or 5]

            # 1. Extraction (with throttled progress updates for large books)
            def on_extract_progress(done_pages: int, total_pages: int):
                pct = 5 + int((done_pages / max(1, total_pages)) * 20)
                if pct - last_committed_pct[0] >= min_pct_step or done_pages == total_pages:
                    last_committed_pct[0] = pct
                    _update_stage(db, doc, f"Extracting text (page {done_pages}/{total_pages})", pct)

            if doc.file_type == "pdf":
                book_data = extract_pdf_book(storage_path, on_progress=on_extract_progress)
                pages = book_data["pages"]
                doc.total_pages = book_data["total_pages"]
                doc.toc_json = json.dumps(book_data["toc"]) if book_data["toc"] else None
                db.commit()
            else:
                pages = extract_text_from_txt(storage_path)
                doc.total_pages = 1

            total_extracted_words = sum(len(p["text"].split()) for p in pages)
            if total_extracted_words == 0:
                doc.processing_status = "failed"
                doc.processing_stage = "Failed"
                doc.error_message = "No extractable text found. Scanned or image-only PDFs require OCR, which is not supported."
                db.commit()
                return

            # 2. Chunking
            raw_chunks = chunk_document(pages)
            if not raw_chunks:
                doc.processing_status = "failed"
                doc.processing_stage = "Failed"
                doc.error_message = "Document text was too short to produce valid semantic chunks."
                db.commit()
                return

            # 3. Dense Embeddings (only when SentenceTransformer is installed locally; skipped cleanly on serverless)
            total_chunks = len(raw_chunks)
            has_dense_model = get_embedding_model() is not None
            embeddings: Optional[List[List[float]]] = None
            if has_dense_model:
                chunk_texts = [c["text_content"] for c in raw_chunks]
                _update_stage(db, doc, f"Embedding 0/{total_chunks} passages...", 32)
                last_committed_pct[0] = 32

                def on_embed_progress(done: int, total: int):
                    pct = 32 + int((done / max(1, total)) * 45)
                    if pct - last_committed_pct[0] >= min_pct_step or done == total:
                        last_committed_pct[0] = pct
                        _update_stage(db, doc, f"Embedding passages ({done}/{total})...", pct)

                embeddings = retrieval_engine.encode_embeddings(
                    chunk_texts,
                    batch_size=64,
                    on_progress=on_embed_progress,
                )

            # 4. Bulk-insert chunks in fast 500-row batches without unneeded ORM overhead
            chunk_mappings = []
            now_ts = utc_now()
            for i, c in enumerate(raw_chunks):
                chunk_mappings.append({
                    "id": generate_uuid(),
                    "document_id": doc.id,
                    "course_id": doc.course_id,
                    "topic_id": None,
                    "chunk_index": c["chunk_index"],
                    "text_content": c["text_content"],
                    "word_count": c["word_count"],
                    "page_number": c.get("page_number"),
                    "start_char": c.get("start_char"),
                    "end_char": c.get("end_char"),
                    "embedding_vector": json.dumps(embeddings[i]) if embeddings is not None else None,
                    "created_at": now_ts,
                })
                if len(chunk_mappings) >= 500:
                    db.bulk_insert_mappings(DocumentChunk, chunk_mappings)
                    chunk_mappings.clear()

            if chunk_mappings:
                db.bulk_insert_mappings(DocumentChunk, chunk_mappings)

            doc.chunk_count = total_chunks
            if defer_indexing:
                doc.processing_status = "processing"
                doc.processing_stage = "Passages indexed. Ready for topic discovery..."
                doc.progress_pct = 75
                db.commit()
                logger.info(f"Document {doc.id} ({doc.original_filename}) chunks saved ({doc.chunk_count}); deferred clustering.")
                return

            _update_stage(db, doc, "Discovering topics & generating quizzes...", 88)

            # 5 & 6. Fit TF-IDF, run adaptive K-Means++ clustering, and generate book-grounded quizzes
            sync_course_topics_and_quizzes(db, doc.course_id)

            doc.processing_status = "completed"
            doc.processing_stage = "Ready"
            doc.progress_pct = 100
            doc.completed_at = datetime.now(timezone.utc)
            db.commit()
            logger.info(f"Document {doc.id} ({doc.original_filename}) processed: {doc.total_pages} pages, {doc.chunk_count} chunks.")

        except Exception as e:
            logger.error(f"Error processing document {document_id}: {e}")
            db.rollback()
            doc = db.query(Document).filter(Document.id == document_id).first()
            if doc:
                doc.processing_status = "failed"
                doc.processing_stage = "Failed"
                doc.error_message = f"Processing error: {str(e)}"
                db.commit()
        finally:
            if temp_storage_to_cleanup and temp_storage_to_cleanup.exists():
                try:
                    temp_storage_to_cleanup.unlink()
                except Exception:
                    pass
            db.close()


@router.post("/courses/{course_id}/documents/presign", response_model=DocumentPresignResponse)
def presign_document_upload(
    course_id: str,
    req: DocumentPresignRequest,
    course: Course = Depends(get_user_course),
):
    """Issue a signed direct-upload URL to Supabase Storage when configured (lifts Vercel 4.5 MB limit to 50 MB)."""
    ext = req.filename.split(".")[-1].lower() if "." in req.filename else ""
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise UnsupportedFileFormatException(ext)

    if not settings.is_supabase_storage_enabled():
        return DocumentPresignResponse(
            direct_upload=False,
            max_file_size_bytes=settings.MAX_UPLOAD_SIZE_BYTES,
        )

    supabase_free_cap = 50 * 1024 * 1024
    if req.file_size_bytes > supabase_free_cap:
        raise StudyPalException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            code="FILE_TOO_LARGE",
            message="File exceeds the 50 MB Supabase Storage free-tier file limit.",
        )

    object_key = f"{course.id}/{uuid.uuid4()}.{ext}"
    bucket = settings.SUPABASE_STORAGE_BUCKET
    signed_url = supabase_storage.create_signed_upload_url(object_key=object_key, bucket=bucket)
    return DocumentPresignResponse(
        direct_upload=True,
        signed_url=signed_url,
        object_key=object_key,
        bucket=bucket,
        max_file_size_bytes=supabase_free_cap,
    )


@router.post("/courses/{course_id}/documents/from-storage", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def register_document_from_storage(
    course_id: str,
    req: DocumentFromStorageRequest,
    background_tasks: BackgroundTasks,
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """Register and index a PDF/TXT file already uploaded directly to Supabase Storage."""
    if not settings.is_supabase_storage_enabled():
        raise StudyPalException(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="STORAGE_NOT_CONFIGURED",
            message="Supabase Storage direct upload is not configured on this server.",
        )

    filename = req.original_filename[:250]
    ext = filename.split(".")[-1].lower() if "." in filename else ""
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise UnsupportedFileFormatException(ext)

    bucket = req.bucket or settings.SUPABASE_STORAGE_BUCKET
    tmp_path = settings.get_upload_path() / f"verify_{uuid.uuid4()}.{ext}"
    handed_off_to_worker = False
    try:
        actual_bytes = await run_in_threadpool(
            supabase_storage.download_object_to_path, req.object_key, tmp_path, bucket
        )
        checksum = await run_in_threadpool(compute_sha256, tmp_path)

        if actual_bytes == 0:
            supabase_storage.delete_object(req.object_key, bucket=bucket)
            raise StudyPalException(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="EMPTY_FILE",
                message="Uploaded file is empty.",
            )

        existing = db.query(Document).filter(
            Document.course_id == course.id,
            Document.content_checksum == checksum,
        ).first()
        if existing:
            if existing.processing_status == "failed":
                old_sb = supabase_storage.parse_storage_ref(existing.storage_identifier)
                if old_sb:
                    supabase_storage.delete_object(old_sb[1], bucket=old_sb[0])
                db.delete(existing)
                db.commit()
            else:
                supabase_storage.delete_object(req.object_key, bucket=bucket)
                raise StudyPalException(
                    status_code=status.HTTP_409_CONFLICT,
                    code="DUPLICATE_DOCUMENT",
                    message=f"This document has already been uploaded to this course ('{existing.original_filename}').",
                )

        document = Document(
            course_id=course.id,
            original_filename=filename,
            storage_identifier=f"sb://{bucket}/{req.object_key}",
            file_type=ext,
            file_size_bytes=actual_bytes,
            content_checksum=checksum,
            processing_status="pending",
            processing_stage="Queued for processing...",
            progress_pct=0,
        )
        db.add(document)
        db.commit()
        db.refresh(document)

        handed_off_to_worker = True
        if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
            await run_in_threadpool(
                process_document_pipeline,
                document.id,
                req.defer_indexing,
                tmp_path,
            )
            db.refresh(document)
        else:
            background_tasks.add_task(
                process_document_pipeline,
                document.id,
                req.defer_indexing,
                tmp_path,
            )

        return _to_document_out(document)
    finally:
        if not handed_off_to_worker and tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass


@router.post("/courses/{course_id}/documents", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    course_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    defer_indexing: bool = Query(default=False),
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """Stream and validate a PDF or TXT study document (including full books up to 150 MB) for indexing."""
    filename = (file.filename or "uploaded_document")[:250]
    ext = filename.split(".")[-1].lower() if "." in filename else ""

    if ext not in settings.ALLOWED_EXTENSIONS:
        raise UnsupportedFileFormatException(ext)

    upload_dir = settings.get_upload_path()
    safe_storage_id = str(upload_dir / f"{uuid.uuid4()}.{ext}")

    # Stream to disk in 1 MB chunks to handle large textbooks safely without memory spikes
    sha = hashlib.sha256()
    total_bytes = 0
    chunk_size = 1024 * 1024

    try:
        with open(safe_storage_id, "wb") as f:
            while True:
                buf = await file.read(chunk_size)
                if not buf:
                    break
                total_bytes += len(buf)
                if total_bytes > settings.MAX_UPLOAD_SIZE_BYTES:
                    f.close()
                    if os.path.exists(safe_storage_id):
                        os.remove(safe_storage_id)
                    raise StudyPalException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        code="FILE_TOO_LARGE",
                        message=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB.",
                    )
                sha.update(buf)
                f.write(buf)
    except StudyPalException:
        raise
    except Exception as e:
        if os.path.exists(safe_storage_id):
            os.remove(safe_storage_id)
        raise StudyPalException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="UPLOAD_WRITE_FAILED",
            message=f"Failed to save uploaded file: {str(e)}",
        )

    if total_bytes == 0:
        if os.path.exists(safe_storage_id):
            os.remove(safe_storage_id)
        raise StudyPalException(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="EMPTY_FILE",
            message="Uploaded file is empty.",
        )

    checksum = sha.hexdigest()

    existing = db.query(Document).filter(
        Document.course_id == course_id,
        Document.content_checksum == checksum
    ).first()
    if existing:
        if existing.processing_status == "failed":
            if os.path.exists(existing.storage_identifier):
                try:
                    os.remove(existing.storage_identifier)
                except Exception:
                    pass
            db.delete(existing)
            db.commit()
        else:
            if os.path.exists(safe_storage_id):
                os.remove(safe_storage_id)
            raise StudyPalException(
                status_code=status.HTTP_409_CONFLICT,
                code="DUPLICATE_DOCUMENT",
                message=f"This document has already been uploaded to this course ('{existing.original_filename}').",
            )

    document = Document(
        course_id=course.id,
        original_filename=filename,
        storage_identifier=safe_storage_id,
        file_type=ext,
        file_size_bytes=total_bytes,
        content_checksum=checksum,
        processing_status="pending",
        processing_stage="Queued for processing...",
        progress_pct=0,
    )
    db.add(document)
    db.flush()

    # Persist file bytes in DB when using serverless or external DB so files survive across ephemeral containers
    if total_bytes <= 25 * 1024 * 1024 and (
        settings._use_tmp_storage() or not settings.get_database_url().startswith("sqlite")
    ):
        with open(safe_storage_id, "rb") as f:
            db.add(DocumentBlob(document_id=document.id, content_bytes=f.read()))

    db.commit()
    db.refresh(document)

    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        await run_in_threadpool(process_document_pipeline, document.id, defer_indexing)
        db.refresh(document)
    else:
        background_tasks.add_task(process_document_pipeline, document.id, defer_indexing)

    return _to_document_out(document)


@router.get("/courses/{course_id}/documents", response_model=List[DocumentOut])
def list_documents(
    course: Course = Depends(get_user_course),
    db: Session = Depends(get_db),
):
    """List all documents uploaded to this course."""
    docs = db.query(Document).filter(Document.course_id == course.id).order_by(Document.uploaded_at.desc()).all()
    return [_to_document_out(d) for d in docs]


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: str,
    db: Session = Depends(get_db),
):
    """Retrieve document details."""
    doc = _get_document_or_404(document_id, db)
    return _to_document_out(doc)


@router.get("/documents/{document_id}/status", response_model=DocumentStatusOut)
def get_document_status(
    document_id: str,
    db: Session = Depends(get_db),
):
    """Check processing status and live progress of an uploaded document."""
    return _get_document_or_404(document_id, db)


@router.get("/documents/{document_id}/chunks", response_model=DocumentChunksPageOut)
def get_document_chunks(
    document_id: str,
    page: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Read extracted book passages paginated or filtered around a specific page number."""
    doc = _get_document_or_404(document_id, db)

    base_q = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id)
    total_chunks = base_q.count()

    if page is not None:
        chunks = (
            base_q.filter(DocumentChunk.page_number >= max(1, page - 1), DocumentChunk.page_number <= page + 2)
            .order_by(DocumentChunk.chunk_index.asc())
            .limit(limit)
            .all()
        )
        if not chunks:
            chunks = base_q.order_by(DocumentChunk.chunk_index.asc()).offset(offset).limit(limit).all()
    else:
        chunks = base_q.order_by(DocumentChunk.chunk_index.asc()).offset(offset).limit(limit).all()

    return DocumentChunksPageOut(
        document_id=doc.id,
        original_filename=doc.original_filename,
        total_pages=doc.total_pages,
        total_chunks=total_chunks,
        offset=offset,
        limit=limit,
        toc=_parse_toc(doc.toc_json),
        chunks=[
            DocumentChunkOut(
                id=c.id,
                document_id=c.document_id,
                document_title=doc.original_filename,
                chunk_index=c.chunk_index,
                text_content=c.text_content,
                page_number=c.page_number,
                word_count=c.word_count,
                topic_id=c.topic_id,
            )
            for c in chunks
        ],
    )


@router.get("/documents/{document_id}/file")
def download_document_file(
    document_id: str,
    db: Session = Depends(get_db),
):
    """Serve the original uploaded PDF or TXT file inline from local storage, Supabase Storage, or database blob."""
    doc = _get_document_or_404(document_id, db)
    media_type = "application/pdf" if doc.file_type == "pdf" else "text/plain"

    sb_ref = supabase_storage.parse_storage_ref(doc.storage_identifier)
    if sb_ref:
        signed_url = supabase_storage.create_signed_download_url(sb_ref[1], bucket=sb_ref[0], expires_in=300)
        return RedirectResponse(url=signed_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    storage_path = Path(doc.storage_identifier)
    if storage_path.exists():
        return FileResponse(
            path=str(storage_path),
            media_type=media_type,
            filename=doc.original_filename,
            content_disposition_type="inline",
        )

    blob = db.query(DocumentBlob).filter(DocumentBlob.document_id == doc.id).first()
    if blob and blob.content_bytes:
        safe_name = doc.original_filename.replace('"', "")
        return Response(
            content=blob.content_bytes,
            media_type=media_type,
            headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
        )

    raise EntityNotFoundException("DocumentFile", document_id)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: str,
    db: Session = Depends(get_db),
):
    """Delete document, stored file, and associated chunks, then refresh course index."""
    doc = _get_document_or_404(document_id, db)
    course_id = doc.course_id

    with get_course_lock(course_id):
        sb_ref = supabase_storage.parse_storage_ref(doc.storage_identifier)
        if sb_ref:
            supabase_storage.delete_object(sb_ref[1], bucket=sb_ref[0])
        elif os.path.exists(doc.storage_identifier):
            try:
                os.remove(doc.storage_identifier)
            except Exception as e:
                logger.warning(f"Failed to delete file {doc.storage_identifier}: {e}")

        db.delete(doc)
        db.commit()
        retrieval_engine.invalidate_course(course_id)
        sync_course_topics_and_quizzes(db, course_id)
    return None


@router.post("/documents/{document_id}/reprocess", response_model=DocumentStatusOut)
async def reprocess_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Trigger complete re-extraction, re-chunking, and re-indexing of a document."""
    doc = _get_document_or_404(document_id, db)

    with get_course_lock(doc.course_id):
        db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
        doc.processing_status = "pending"
        doc.processing_stage = "Queued for reprocessing..."
        doc.progress_pct = 0
        doc.error_message = None
        doc.chunk_count = 0
        db.commit()

    retrieval_engine.invalidate_course(doc.course_id)
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        await run_in_threadpool(process_document_pipeline, doc.id)
        db.refresh(doc)
    else:
        background_tasks.add_task(process_document_pipeline, doc.id)
    return doc


@router.post("/documents/{document_id}/complete-indexing", response_model=DocumentOut)
async def complete_document_indexing(
    document_id: str,
    db: Session = Depends(get_db),
):
    """Resume and finish indexing for an interrupted or deferred document without re-uploading."""
    doc = _get_document_or_404(document_id, db)

    if doc.chunk_count == 0:
        await run_in_threadpool(process_document_pipeline, doc.id, True)
        db.refresh(doc)
        if doc.processing_status == "failed" or doc.chunk_count == 0:
            return _to_document_out(doc)

    with get_course_lock(doc.course_id):
        has_topics = db.query(Topic.id).filter(Topic.course_id == doc.course_id).first() is not None
        if not has_topics:
            sync_course_topics_and_quizzes(db, doc.course_id, skip_quizzes=True)
        generate_questions_for_course(
            db,
            doc.course_id,
            questions_per_topic=6,
            replace_extracted=False,
        )
        doc = _get_document_or_404(document_id, db)
        doc.processing_status = "completed"
        doc.processing_stage = "Ready"
        doc.progress_pct = 100
        doc.error_message = None
        doc.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(doc)
        return _to_document_out(doc)
