import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import axios from 'axios';
import { api, getApiErrorMessage } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import { Course, DocumentItem } from '../../types';
import { BookReaderDrawer } from '../../components/BookReaderDrawer';
import {
  FolderPlus,
  Upload,
  FileText,
  CheckCircle2,
  Clock,
  AlertCircle,
  Trash2,
  RefreshCw,
  Edit2,
  Check,
  X,
  BookOpen,
  ArrowRight,
  Layers,
  Loader2,
  Info,
} from 'lucide-react';

interface PresignResp {
  direct_upload: boolean;
  signed_url?: string;
  object_key?: string;
  bucket?: string;
  max_file_size_bytes: number;
}

export const CoursesPage: React.FC = () => {
  const { courses, activeCourse, setActiveCourseId, refreshCourses } = useCourses();
  const [searchParams, setSearchParams] = useSearchParams();
  const newCourseInputRef = useRef<HTMLInputElement>(null);
  const loadSeqRef = useRef(0);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [newCourseName, setNewCourseName] = useState('');
  const [newCourseDesc, setNewCourseDesc] = useState('');
  const [courseActionError, setCourseActionError] = useState<string | null>(null);

  // Course edit & delete confirm
  const [editingCourseId, setEditingCourseId] = useState<string | null>(null);
  const [editCourseName, setEditCourseName] = useState('');
  const [confirmDeleteCourseId, setConfirmDeleteCourseId] = useState<string | null>(null);

  // Multi-file upload & multi-phase indexing UX
  const [serverlessSync, setServerlessSync] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadPhase, setUploadPhase] = useState<'transfer' | 'indexing'>('transfer');
  const [indexingStep, setIndexingStep] = useState<'idle' | 'extracting' | 'clustering' | 'quizzes'>('idle');
  const [uploadPct, setUploadPct] = useState(0);
  const [uploadFilename, setUploadFilename] = useState<string | null>(null);
  const [uploadQueuePos, setUploadQueuePos] = useState<{ current: number; total: number } | null>(null);
  const [indexingElapsedSec, setIndexingElapsedSec] = useState(0);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [finishingDocId, setFinishingDocId] = useState<string | null>(null);
  const [confirmDeleteDocId, setConfirmDeleteDocId] = useState<string | null>(null);

  // Book reader drawer
  const [readerDocId, setReaderDocId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .get<{ serverless_sync?: boolean }>('/health/ready', { baseURL: '/' })
      .then((res) => {
        if (!cancelled) {
          setServerlessSync(Boolean(res.data?.serverless_sync));
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (searchParams.get('new') === '1') {
      newCourseInputRef.current?.focus();
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  // Live elapsed timer during Step 2 (server-side NLP extraction/indexing after 100% transfer)
  useEffect(() => {
    if (!isUploading || uploadPhase !== 'indexing') {
      setIndexingElapsedSec(0);
      return;
    }
    const start = Date.now();
    const timer = setInterval(() => {
      setIndexingElapsedSec(Math.floor((Date.now() - start) / 1000));
    }, 500);
    return () => clearInterval(timer);
  }, [isUploading, uploadPhase]);

  const loadDocuments = useCallback(async (courseId: string) => {
    const seq = ++loadSeqRef.current;
    setLoadingDocs(true);
    try {
      const res = await api.get<DocumentItem[]>(`/courses/${courseId}/documents`);
      if (seq === loadSeqRef.current) {
        setDocuments(res.data);
      }
    } catch (e) {
      console.error(e);
    } finally {
      if (seq === loadSeqRef.current) {
        setLoadingDocs(false);
      }
    }
  }, []);

  useEffect(() => {
    setDocuments([]);
    setUploadError(null);
    if (activeCourse?.id) {
      loadDocuments(activeCourse.id);
    }
  }, [activeCourse?.id, loadDocuments]);

  const hasBusyDocs = documents.some(
    (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
  );

  // Auto-poll while any document is pending or processing in persistent background mode
  useEffect(() => {
    if (!activeCourse?.id || !hasBusyDocs || serverlessSync) return;

    const timer = setInterval(async () => {
      try {
        const res = await api.get<DocumentItem[]>(`/courses/${activeCourse.id}/documents`);
        setDocuments(res.data);
        const stillBusy = res.data.some(
          (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
        );
        if (!stillBusy) {
          await refreshCourses(activeCourse.id);
        }
      } catch (e) {
        console.error(e);
      }
    }, 1500);

    return () => clearInterval(timer);
  }, [activeCourse?.id, hasBusyDocs, serverlessSync, refreshCourses]);

  const handleCreateCourse = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCourseName.trim()) return;
    setCourseActionError(null);
    try {
      const res = await api.post<Course>('/courses', {
        name: newCourseName.trim(),
        description: newCourseDesc.trim() || undefined,
      });
      setNewCourseName('');
      setNewCourseDesc('');
      await refreshCourses(res.data.id);
    } catch (err) {
      setCourseActionError(getApiErrorMessage(err, 'Failed to create course'));
    }
  };

  const handleRenameCourse = async (courseId: string) => {
    if (!editCourseName.trim()) return;
    setCourseActionError(null);
    try {
      await api.patch<Course>(`/courses/${courseId}`, { name: editCourseName.trim() });
      setEditingCourseId(null);
      await refreshCourses(courseId);
    } catch (err) {
      setCourseActionError(getApiErrorMessage(err, 'Failed to rename course'));
    }
  };

  const handleDeleteCourse = async (courseId: string) => {
    try {
      await api.delete(`/courses/${courseId}`);
      setConfirmDeleteCourseId(null);
      await refreshCourses();
    } catch (err) {
      setCourseActionError(getApiErrorMessage(err, 'Failed to delete course'));
    }
  };

  const uploadFiles = async (files: File[]) => {
    if (!activeCourse || files.length === 0) return;
    setUploadError(null);
    setIsUploading(true);
    const errors: string[] = [];

    try {
      for (let i = 0; i < files.length; i++) {
        const file = files[i];
        setUploadPhase('transfer');
        setIndexingStep('idle');
        setUploadPct(0);
        setUploadFilename(file.name);
        setUploadQueuePos(files.length > 1 ? { current: i + 1, total: files.length } : null);

        try {
          let uploadedDoc: DocumentItem | null = null;
          // 1. Check if direct Supabase Storage signed upload is enabled (lifts Vercel 4.5 MB limit to 50 MB)
          let usedDirect = false;
          try {
            const presignRes = await api.post<PresignResp>(
              `/courses/${activeCourse.id}/documents/presign`,
              { filename: file.name, file_size_bytes: file.size }
            );
            if (presignRes.data.direct_upload && presignRes.data.signed_url && presignRes.data.object_key) {
              usedDirect = true;
              const contentType =
                file.name.toLowerCase().endsWith('.pdf') ? 'application/pdf' : 'text/plain';
              await axios.put(presignRes.data.signed_url, file, {
                headers: { 'Content-Type': contentType },
                onUploadProgress: (evt) => {
                  if (evt.total) {
                    const pct = Math.round((evt.loaded / evt.total) * 100);
                    setUploadPct(pct);
                    if (pct >= 100) {
                      setUploadPhase('indexing');
                      setIndexingStep('extracting');
                    }
                  }
                },
              });
              setUploadPct(100);
              setUploadPhase('indexing');
              setIndexingStep('extracting');
              const fromStorageRes = await api.post<DocumentItem>(
                `/courses/${activeCourse.id}/documents/from-storage`,
                {
                  original_filename: file.name,
                  object_key: presignRes.data.object_key,
                  bucket: presignRes.data.bucket,
                  file_size_bytes: file.size,
                  defer_indexing: serverlessSync,
                }
              );
              uploadedDoc = fromStorageRes.data;
            }
          } catch (directErr) {
            // If presign itself failed with validation (e.g. > 50 MB / unsupported ext), surface it; otherwise fall back
            const status = (directErr as { response?: { status?: number } })?.response?.status;
            if (status === 400 || status === 413) {
              throw directErr;
            }
            if (usedDirect) {
              throw directErr;
            }
          }

          if (!usedDirect) {
            const formData = new FormData();
            formData.append('file', file);
            const uploadUrl = serverlessSync
              ? `/courses/${activeCourse.id}/documents?defer_indexing=true`
              : `/courses/${activeCourse.id}/documents`;
            const mpRes = await api.post<DocumentItem>(uploadUrl, formData, {
              headers: { 'Content-Type': 'multipart/form-data' },
              onUploadProgress: (evt) => {
                if (evt.total) {
                  const pct = Math.round((evt.loaded / evt.total) * 100);
                  setUploadPct(pct);
                  if (pct >= 100) {
                    setUploadPhase('indexing');
                    setIndexingStep('extracting');
                  }
                }
              },
            });
            uploadedDoc = mpRes.data;
          }

          // When serverless split-stage indexing is active, run topic clustering & quiz generation in fast discrete calls
          if (serverlessSync && uploadedDoc && uploadedDoc.processing_status !== 'completed') {
            setUploadPhase('indexing');
            setIndexingStep('clustering');
            await api.post(`/courses/${activeCourse.id}/topics/recluster`, {
              generate_quizzes: false,
            });
            setIndexingStep('quizzes');
            await api.post(`/courses/${activeCourse.id}/quizzes/generate`, {
              questions_per_topic: 6,
              replace_extracted: false,
            });
          }
        } catch (err) {
          errors.push(`${file.name}: ${getApiErrorMessage(err, 'Upload failed')}`);
        }
      }

      if (errors.length > 0) {
        setUploadError(errors.join(' | '));
      }
      await loadDocuments(activeCourse.id);
      await refreshCourses(activeCourse.id);
    } finally {
      setIsUploading(false);
      setUploadPhase('transfer');
      setIndexingStep('idle');
      setUploadPct(0);
      setUploadFilename(null);
      setUploadQueuePos(null);
    }
  };

  const handleFileInput = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return;
    const files = Array.from(e.target.files);
    e.target.value = '';
    await uploadFiles(files);
  };

  const handleDrop = async (e: React.DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length > 0) {
      await uploadFiles(files);
    }
  };

  const handleDeleteDocument = async (docId: string) => {
    if (!activeCourse) return;
    try {
      await api.delete(`/documents/${docId}`);
      setConfirmDeleteDocId(null);
      await loadDocuments(activeCourse.id);
      await refreshCourses(activeCourse.id);
    } catch (err) {
      setUploadError(getApiErrorMessage(err, 'Failed to delete document'));
    }
  };

  const handleReprocessDocument = async (docId: string) => {
    if (!activeCourse) return;
    setUploadError(null);
    try {
      await api.post(`/documents/${docId}/reprocess`);
      await loadDocuments(activeCourse.id);
      await refreshCourses(activeCourse.id);
    } catch (err) {
      setUploadError(getApiErrorMessage(err, 'Failed to start reprocessing'));
    }
  };

  const handleCompleteIndexing = async (docId: string) => {
    if (!activeCourse) return;
    setUploadError(null);
    setFinishingDocId(docId);
    try {
      await api.post(`/documents/${docId}/complete-indexing`);
      await loadDocuments(activeCourse.id);
      await refreshCourses(activeCourse.id);
    } catch (err) {
      setUploadError(getApiErrorMessage(err, 'Failed to finish indexing'));
    } finally {
      setFinishingDocId(null);
    }
  };

  const formatFileSize = (bytes: number) => {
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    return `${(bytes / 1024).toFixed(1)} KB`;
  };

  const hasReadyDocs = documents.some((d) => d.processing_status === 'completed');

  return (
    <div className="space-y-6">
      <div className="pb-5 border-b border-hairline">
        <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">
          Step 1 · Course Registry &amp; Document Ingestion
        </p>
        <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
          Course Materials &amp; PDF Indexing Pipeline
        </h1>
        <p className="text-sm text-ink-muted mt-1 max-w-3xl">
          Create or select a course on the left, then upload selectable-text PDF or TXT study materials.
          Every uploaded document passes through page-preserving text extraction, 200-word overlapping passage
          segmentation, K-Means++ topic clustering, and deterministic MCQ generation.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Courses */}
        <div className="lg:col-span-4 space-y-5">
          <div className="bg-surface border border-hairline rounded-lg p-5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-subtle mb-3 flex items-center gap-1.5">
              <FolderPlus className="w-3.5 h-3.5 text-cobalt-700" />
              Create New Course
            </h2>
            {courseActionError && (
              <div className="mb-3 p-2.5 bg-red-50 border border-red-200 rounded text-xs text-red-800">
                {courseActionError}
              </div>
            )}
            <form onSubmit={handleCreateCourse} className="space-y-2.5">
              <input
                ref={newCourseInputRef}
                type="text"
                required
                placeholder="Course name (e.g. Operating Systems)"
                value={newCourseName}
                onChange={(e) => setNewCourseName(e.target.value)}
                className="w-full px-3 py-2 bg-paper border border-hairline rounded-md text-ink placeholder-ink-subtle text-sm focus:border-cobalt-600 focus:bg-surface focus:outline-none"
              />
              <textarea
                placeholder="Optional academic scope or textbook reference"
                rows={2}
                value={newCourseDesc}
                onChange={(e) => setNewCourseDesc(e.target.value)}
                className="w-full px-3 py-2 bg-paper border border-hairline rounded-md text-ink placeholder-ink-subtle text-sm focus:border-cobalt-600 focus:bg-surface focus:outline-none resize-none"
              />
              <button
                type="submit"
                className="w-full py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white font-semibold text-sm rounded-md transition"
              >
                Create Course
              </button>
            </form>
          </div>

          <div className="bg-surface border border-hairline rounded-lg overflow-hidden">
            <div className="px-5 py-3 border-b border-hairline bg-rail/50 text-xs font-semibold uppercase tracking-wider text-ink-subtle">
              Registered Courses ({courses.length})
            </div>
            {courses.length === 0 ? (
              <div className="p-5 text-xs text-ink-subtle">No courses yet. Create one above.</div>
            ) : (
              <div className="divide-y divide-hairline">
                {courses.map((c) => {
                  const isSelected = activeCourse?.id === c.id;
                  const isEditing = editingCourseId === c.id;
                  const isConfirmDelete = confirmDeleteCourseId === c.id;

                  return (
                    <div
                      key={c.id}
                      onClick={() => {
                        if (!isEditing) setActiveCourseId(c.id);
                      }}
                      className={`p-3.5 cursor-pointer transition ${
                        isSelected ? 'bg-cobalt-50/70 border-l-2 border-l-cobalt-700' : 'hover:bg-paper'
                      }`}
                    >
                      {isEditing ? (
                        <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="text"
                            value={editCourseName}
                            onChange={(e) => setEditCourseName(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') handleRenameCourse(c.id);
                              if (e.key === 'Escape') setEditingCourseId(null);
                            }}
                            autoFocus
                            className="flex-1 px-2 py-1 text-sm border border-cobalt-600 rounded bg-surface focus:outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => handleRenameCourse(c.id)}
                            className="p-1 text-emerald-700 hover:bg-emerald-50 rounded"
                            title="Save"
                          >
                            <Check className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingCourseId(null)}
                            className="p-1 text-ink-subtle hover:bg-rail rounded"
                            title="Cancel"
                          >
                            <X className="w-4 h-4" />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-ink truncate">{c.name}</p>
                            <p className="text-[11px] font-mono text-ink-subtle mt-0.5">
                              {c.document_count} files · {c.topic_count} topics · {c.question_count ?? 0} questions
                            </p>
                          </div>
                          <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingCourseId(c.id);
                                setEditCourseName(c.name);
                              }}
                              className="p-1 text-ink-subtle hover:text-ink rounded"
                              title="Rename course"
                            >
                              <Edit2 className="w-3.5 h-3.5" />
                            </button>
                            {isConfirmDelete ? (
                              <div className="flex items-center gap-1 text-[11px]">
                                <button
                                  type="button"
                                  onClick={() => handleDeleteCourse(c.id)}
                                  className="px-1.5 py-0.5 bg-red-700 text-white rounded font-medium"
                                >
                                  Delete
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteCourseId(null)}
                                  className="px-1.5 py-0.5 border border-hairline rounded text-ink-muted"
                                >
                                  No
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteCourseId(c.id)}
                                className="p-1 text-ink-subtle hover:text-red-700 rounded"
                                title="Delete course"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Upload & Document List */}
        <div className="lg:col-span-8">
          {!activeCourse ? (
            <div className="bg-surface border border-hairline rounded-lg p-12 text-center text-sm text-ink-subtle">
              Select or create a course on the left to upload PDFs and run the extraction pipeline.
            </div>
          ) : (
            <div className="bg-surface border border-hairline rounded-lg p-6 space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-hairline">
                <div>
                  <h2 className="font-serif text-xl font-medium text-ink">{activeCourse.name}</h2>
                  <p className="text-xs text-ink-subtle mt-0.5">
                    {activeCourse.description || 'Upload one or multiple PDF / TXT course documents below.'}
                  </p>
                </div>

                {hasReadyDocs && (
                  <div className="flex items-center gap-2 shrink-0">
                    <Link
                      to="/topics"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-hairline rounded-md bg-paper hover:bg-rail text-ink transition"
                    >
                      <Layers className="w-3.5 h-3.5 text-cobalt-700" />
                      Extracted Topics
                    </Link>
                    <Link
                      to="/quiz"
                      className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold bg-cobalt-700 hover:bg-cobalt-800 text-white rounded-md transition"
                    >
                      Take Quiz <ArrowRight className="w-3.5 h-3.5" />
                    </Link>
                  </div>
                )}
              </div>

              {/* Dropzone with 2-phase Upload + Indexing Pipeline Progress */}
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={handleDrop}
                className={`block border-2 border-dashed rounded-lg p-6 text-center cursor-pointer transition ${
                  isDragging
                    ? 'border-cobalt-600 bg-cobalt-50/50'
                    : 'border-hairline bg-paper/60 hover:border-cobalt-600/60 hover:bg-paper'
                } ${isUploading ? 'pointer-events-none' : ''}`}
              >
                {isUploading ? (
                  <div className="max-w-md mx-auto space-y-3 text-left">
                    {uploadPhase === 'transfer' ? (
                      <>
                        <div className="flex items-center justify-between text-xs font-semibold text-ink">
                          <span className="inline-flex items-center gap-2 truncate">
                            <Loader2 className="w-4 h-4 animate-spin text-cobalt-700 shrink-0" />
                            <span>
                              Step 1/2 · Transferring{' '}
                              {uploadQueuePos ? `(${uploadQueuePos.current} of ${uploadQueuePos.total}) ` : ''}
                              {uploadFilename}
                            </span>
                          </span>
                          <span className="font-mono text-cobalt-700 shrink-0">{uploadPct}%</span>
                        </div>
                        <div className="w-full h-2 bg-rail rounded-full overflow-hidden">
                          <div
                            className="h-full bg-cobalt-700 transition-all duration-150"
                            style={{ width: `${Math.max(4, uploadPct)}%` }}
                          />
                        </div>
                        <p className="text-[11px] text-ink-subtle">
                          Sending document bytes securely. NLP extraction begins automatically once transfer finishes.
                        </p>
                      </>
                    ) : (
                      <div className="p-3.5 rounded-md bg-cobalt-50/80 border border-cobalt-100 space-y-2.5">
                        <div className="flex items-center justify-between text-xs font-semibold text-cobalt-900">
                          <span className="inline-flex items-center gap-2 truncate">
                            <Loader2 className="w-4 h-4 animate-spin text-cobalt-700 shrink-0" />
                            <span>
                              Step 2/2 ·{' '}
                              {indexingStep === 'clustering'
                                ? `Discovering Topics for ${uploadFilename}`
                                : indexingStep === 'quizzes'
                                ? `Generating Quizzes & Finalizing ${uploadFilename}`
                                : `Extracting & Segmenting ${uploadFilename}`}
                            </span>
                          </span>
                          <span className="font-mono text-cobalt-700 shrink-0">
                            {indexingElapsedSec}s elapsed
                          </span>
                        </div>
                        <div className="w-full h-1.5 bg-cobalt-100 rounded-full overflow-hidden">
                          <div
                            className={`h-full bg-cobalt-700 rounded-full transition-all duration-300 ${
                              indexingStep === 'quizzes'
                                ? 'w-5/6'
                                : indexingStep === 'clustering'
                                ? 'w-3/5'
                                : 'w-1/3 animate-pulse'
                            }`}
                          />
                        </div>
                        <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-[11px] text-cobalt-900">
                          <li className="flex items-center gap-1.5">
                            {indexingStep === 'clustering' || indexingStep === 'quizzes' ? (
                              <Check className="w-3.5 h-3.5 text-emerald-700 shrink-0" />
                            ) : (
                              <Loader2 className="w-3 h-3 animate-spin text-cobalt-700 shrink-0" />
                            )}
                            <span>1. Extract pages &amp; TOC (PyMuPDF)</span>
                          </li>
                          <li className="flex items-center gap-1.5">
                            {indexingStep === 'clustering' || indexingStep === 'quizzes' ? (
                              <Check className="w-3.5 h-3.5 text-emerald-700 shrink-0" />
                            ) : (
                              <Loader2 className="w-3 h-3 animate-spin text-cobalt-700 shrink-0" />
                            )}
                            <span>2. Segment 200-word chunks</span>
                          </li>
                          <li className="flex items-center gap-1.5">
                            {indexingStep === 'quizzes' ? (
                              <Check className="w-3.5 h-3.5 text-emerald-700 shrink-0" />
                            ) : indexingStep === 'clustering' ? (
                              <Loader2 className="w-3 h-3 animate-spin text-cobalt-700 shrink-0" />
                            ) : (
                              <span className="w-3 text-center text-ink-subtle">○</span>
                            )}
                            <span>3. Run K-Means++ topic discovery</span>
                          </li>
                          <li className="flex items-center gap-1.5">
                            {indexingStep === 'quizzes' ? (
                              <Loader2 className="w-3 h-3 animate-spin text-cobalt-700 shrink-0" />
                            ) : (
                              <span className="w-3 text-center text-ink-subtle">○</span>
                            )}
                            <span>4. Synthesize book-grounded MCQs</span>
                          </li>
                        </ul>
                      </div>
                    )}
                  </div>
                ) : (
                  <>
                    <Upload className="w-6 h-6 text-cobalt-700 mx-auto mb-2.5" />
                    <p className="text-sm font-medium text-ink">
                      Drop one or multiple PDF books / notes here, or click to browse
                    </p>
                    <p className="text-xs text-ink-subtle mt-1">
                      Accepts selectable-text <span className="font-mono">.pdf</span> and{' '}
                      <span className="font-mono">.txt</span> files (multiple selection supported)
                    </p>
                  </>
                )}
                <input
                  type="file"
                  accept=".pdf,.txt"
                  multiple
                  onChange={handleFileInput}
                  disabled={isUploading}
                  className="hidden"
                />
              </label>

              {uploadError && (
                <div className="p-3 bg-red-50 border border-red-200 rounded-md text-red-800 text-xs flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>{uploadError}</span>
                </div>
              )}

              {/* Ready CTA Strip */}
              {hasReadyDocs && !hasBusyDocs && (activeCourse.topic_count || 0) > 0 && (
                <div className="p-4 rounded-lg bg-emerald-50/70 border border-emerald-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="flex items-start gap-2.5">
                    <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0 mt-0.5" />
                    <div className="text-xs text-emerald-950">
                      <p className="font-semibold">
                        Indexing complete: {activeCourse.topic_count} topics &amp;{' '}
                        {activeCourse.question_count ?? 0} verifiable quiz questions ready
                      </p>
                      <p className="text-emerald-800 mt-0.5">
                        Inspect extracted topic clusters and source passages, or evaluate mastery with a quiz.
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Link
                      to="/topics"
                      className="px-3 py-1.5 rounded-md bg-surface border border-emerald-300 text-emerald-900 text-xs font-semibold hover:bg-emerald-100/60 transition"
                    >
                      Explore Topics
                    </Link>
                    <Link
                      to="/quiz"
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold transition"
                    >
                      Start Quiz <ArrowRight className="w-3.5 h-3.5" />
                    </Link>
                  </div>
                </div>
              )}

              {/* Documents Shelf */}
              <div className="space-y-3">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-subtle">
                  Indexed Course Documents ({loadingDocs ? '...' : documents.length})
                </h3>

                {loadingDocs ? (
                  <div className="py-10 px-4 border border-hairline rounded-md bg-paper/50 text-xs text-ink-muted flex items-center justify-center gap-2">
                    <Loader2 className="w-4 h-4 animate-spin text-cobalt-700" />
                    <span>Fetching indexed documents for "{activeCourse.name}"...</span>
                  </div>
                ) : documents.length === 0 ? (
                  <div className="py-10 text-center border border-hairline rounded-md bg-paper/50 text-sm text-ink-subtle">
                    No files uploaded to this course yet.
                  </div>
                ) : (
                  <div className="divide-y divide-hairline border border-hairline rounded-lg overflow-hidden">
                    {documents.map((doc) => (
                      <div key={doc.id} className="p-4 bg-surface space-y-2.5">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                          <div className="flex items-start gap-3 min-w-0">
                            <div className="p-2 bg-paper border border-hairline rounded-md text-cobalt-700 shrink-0">
                              <FileText className="w-4 h-4" />
                            </div>
                            <div className="min-w-0">
                              <p className="text-sm font-semibold text-ink truncate">
                                {doc.original_filename}
                              </p>
                              <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-subtle font-mono mt-0.5">
                                <span className="uppercase text-[10px] px-1.5 py-0.5 bg-rail rounded text-ink-muted font-semibold">
                                  {doc.file_type}
                                </span>
                                <span>{formatFileSize(doc.file_size_bytes)}</span>
                                {doc.total_pages && <span>· {doc.total_pages} pages</span>}
                                <span>· {doc.chunk_count} passages</span>
                                {doc.toc && doc.toc.length > 0 && (
                                  <span>· {doc.toc.length} outline sections</span>
                                )}
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-2 shrink-0 flex-wrap">
                            {doc.processing_status === 'completed' && (
                              <>
                                <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-800 bg-emerald-50 border border-emerald-200 px-2.5 py-1 rounded-full">
                                  <CheckCircle2 className="w-3.5 h-3.5" /> Ready
                                </span>
                                <button
                                  type="button"
                                  onClick={() => setReaderDocId(doc.id)}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium border border-hairline bg-paper hover:bg-rail text-ink rounded-md transition"
                                >
                                  <BookOpen className="w-3.5 h-3.5 text-cobalt-700" />
                                  Read
                                </button>
                              </>
                            )}
                            {(doc.processing_status === 'pending' || doc.processing_status === 'processing') && (
                              <>
                                <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-800 bg-amber-50 border border-amber-200 px-2.5 py-1 rounded-full">
                                  <Clock className="w-3.5 h-3.5 animate-spin" /> Indexing
                                </span>
                                {(serverlessSync || doc.chunk_count > 0) && (
                                  <button
                                    type="button"
                                    onClick={() => handleCompleteIndexing(doc.id)}
                                    disabled={finishingDocId === doc.id}
                                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold bg-cobalt-700 hover:bg-cobalt-800 text-white rounded-md transition disabled:opacity-60"
                                  >
                                    {finishingDocId === doc.id ? (
                                      <>
                                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                        Finalizing...
                                      </>
                                    ) : (
                                      <>Finish Indexing</>
                                    )}
                                  </button>
                                )}
                              </>
                            )}
                            {doc.processing_status === 'failed' && (
                              <span className="inline-flex items-center gap-1 text-xs font-medium text-red-800 bg-red-50 border border-red-200 px-2.5 py-1 rounded-full">
                                <AlertCircle className="w-3.5 h-3.5" /> Failed
                              </span>
                            )}

                            <button
                              type="button"
                              onClick={() => handleReprocessDocument(doc.id)}
                              disabled={doc.processing_status === 'processing'}
                              className="p-1.5 text-ink-subtle hover:text-ink hover:bg-paper rounded transition disabled:opacity-40"
                              title="Reprocess document"
                            >
                              <RefreshCw className="w-4 h-4" />
                            </button>

                            {confirmDeleteDocId === doc.id ? (
                              <div className="flex items-center gap-1 text-xs">
                                <button
                                  type="button"
                                  onClick={() => handleDeleteDocument(doc.id)}
                                  className="px-2 py-1 bg-red-700 text-white rounded font-medium"
                                >
                                  Confirm
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteDocId(null)}
                                  className="px-2 py-1 border border-hairline rounded text-ink-muted"
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteDocId(doc.id)}
                                className="p-1.5 text-ink-subtle hover:text-red-700 hover:bg-paper rounded transition"
                                title="Delete document"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            )}
                          </div>
                        </div>

                        {(doc.processing_status === 'pending' || doc.processing_status === 'processing') && (
                          <div className="space-y-1.5 pt-1">
                            <div className="flex items-center justify-between text-xs text-ink-muted">
                              <span>{doc.processing_stage || 'Processing document...'}</span>
                              <span className="font-mono">{doc.progress_pct}%</span>
                            </div>
                            <div className="w-full h-1.5 bg-rail rounded-full overflow-hidden">
                              <div
                                className="h-full bg-cobalt-700 transition-all duration-300"
                                style={{ width: `${Math.max(5, doc.progress_pct)}%` }}
                              />
                            </div>
                            {doc.chunk_count > 0 && serverlessSync && (
                              <p className="text-[11px] text-amber-800">
                                {doc.chunk_count} passages are already saved in PostgreSQL. Click{' '}
                                <strong>Finish Indexing</strong> above to complete topic/quiz setup without re-uploading.
                              </p>
                            )}
                          </div>
                        )}

                        {doc.processing_status === 'failed' && doc.error_message && (
                          <div className="p-2.5 bg-red-50 border border-red-200 rounded text-xs text-red-800">
                            {doc.error_message}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Academic Methodology Footnote */}
              <div className="p-3.5 rounded-md bg-paper border border-hairline text-xs text-ink-muted flex items-start gap-2.5">
                <Info className="w-4 h-4 text-cobalt-700 shrink-0 mt-0.5" />
                <div>
                  <strong className="text-ink">Ingestion Methodology:</strong> Documents are parsed via{' '}
                  <span className="font-mono">PyMuPDF</span> with layout-ordered block reading and header/footer
                  stripping, segmented into ~200-word overlapping passages (<span className="font-mono">30-word</span>{' '}
                  context window), and stored with page-level provenance for zero-hallucination retrieval.
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      <BookReaderDrawer
        documentId={readerDocId}
        initialPage={1}
        onClose={() => setReaderDocId(null)}
      />
    </div>
  );
};
