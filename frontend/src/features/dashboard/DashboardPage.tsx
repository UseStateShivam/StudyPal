import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, getApiErrorMessage } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import { DocumentItem, RecommendationResponse, CourseProgressOverview } from '../../types';
import { BookReaderDrawer } from '../../components/BookReaderDrawer';
import {
  ArrowRight,
  BookOpen,
  FileText,
  CheckCircle2,
  Clock,
  AlertCircle,
  Plus,
  Loader2,
} from 'lucide-react';

export const DashboardPage: React.FC = () => {
  const { courses, activeCourse, loadingCourses, refreshCourses } = useCourses();
  const navigate = useNavigate();
  const loadSeqRef = useRef(0);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [recs, setRecs] = useState<RecommendationResponse | null>(null);
  const [progress, setProgress] = useState<CourseProgressOverview | null>(null);
  const [loadingDetails, setLoadingDetails] = useState(false);

  // Quick course creation when account has zero courses
  const [quickCourseName, setQuickCourseName] = useState('');
  const [quickCourseDesc, setQuickCourseDesc] = useState('');
  const [creatingCourse, setCreatingCourse] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // Book reader state
  const [readerDocId, setReaderDocId] = useState<string | null>(null);
  const [readerPage, setReaderPage] = useState<number | undefined>(undefined);
  const [readerSnippet, setReaderSnippet] = useState<string | undefined>(undefined);

  const loadCourseOverview = useCallback(async (courseId: string) => {
    const seq = ++loadSeqRef.current;
    try {
      setLoadingDetails(true);
      const [docsRes, recRes, progRes] = await Promise.all([
        api.get<DocumentItem[]>(`/courses/${courseId}/documents`),
        api.get<RecommendationResponse>(`/courses/${courseId}/recommendations`),
        api.get<CourseProgressOverview>(`/courses/${courseId}/progress`),
      ]);
      if (seq !== loadSeqRef.current) return;
      setDocuments(docsRes.data);
      setRecs(recRes.data);
      setProgress(progRes.data);
    } catch (e) {
      console.error(e);
    } finally {
      if (seq === loadSeqRef.current) {
        setLoadingDetails(false);
      }
    }
  }, []);

  useEffect(() => {
    setDocuments([]);
    setRecs(null);
    setProgress(null);
    if (activeCourse?.id) {
      loadCourseOverview(activeCourse.id);
    } else {
      loadSeqRef.current++;
      setLoadingDetails(false);
    }
  }, [activeCourse?.id, loadCourseOverview]);

  const hasPending = documents.some(
    (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
  );

  // Poll if any document in the active course is still extracting/indexing
  useEffect(() => {
    if (!activeCourse?.id || !hasPending) return;

    const timer = setInterval(async () => {
      try {
        const docsRes = await api.get<DocumentItem[]>(`/courses/${activeCourse.id}/documents`);
        setDocuments(docsRes.data);
        const stillBusy = docsRes.data.some(
          (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
        );
        if (!stillBusy) {
          await refreshCourses(activeCourse.id);
          await loadCourseOverview(activeCourse.id);
        }
      } catch (e) {
        console.error(e);
      }
    }, 1500);

    return () => clearInterval(timer);
  }, [activeCourse?.id, hasPending, refreshCourses, loadCourseOverview]);

  const handleQuickCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickCourseName.trim()) return;
    setCreateError(null);
    setCreatingCourse(true);
    try {
      const res = await api.post('/courses', {
        name: quickCourseName.trim(),
        description: quickCourseDesc.trim() || undefined,
      });
      setQuickCourseName('');
      setQuickCourseDesc('');
      await refreshCourses(res.data.id);
      navigate('/courses');
    } catch (err) {
      setCreateError(getApiErrorMessage(err, 'Could not create course'));
    } finally {
      setCreatingCourse(false);
    }
  };

  if (loadingCourses) {
    return (
      <div className="py-20 text-center text-sm text-ink-subtle">
        Loading workspace...
      </div>
    );
  }

  if (courses.length === 0) {
    return (
      <div className="max-w-xl mx-auto mt-8 bg-surface border border-hairline rounded-lg p-8">
        <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle mb-2">
          Getting Started
        </p>
        <h1 className="font-serif text-2xl font-medium text-ink">
          Create your first course to upload a book or notes
        </h1>
        <p className="text-sm text-ink-muted mt-2 leading-relaxed">
          Organize study materials by academic subject. Upload selectable-text PDF or TXT notes to
          automatically extract concept topics, search verbatim passages with page citations, and track topic
          mastery via Bayesian Knowledge Tracing.
        </p>

        {createError && (
          <div className="mt-4 p-3 bg-red-50 border border-red-200 rounded-md text-xs text-red-800">
            {createError}
          </div>
        )}

        <form onSubmit={handleQuickCreate} className="mt-6 space-y-3">
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1">Course Title</label>
            <input
              type="text"
              required
              value={quickCourseName}
              onChange={(e) => setQuickCourseName(e.target.value)}
              placeholder="e.g. Operating Systems, Organic Chemistry, Linear Algebra"
              className="w-full px-3 py-2 bg-paper border border-hairline rounded-md text-sm text-ink focus:outline-none focus:border-cobalt-600 focus:bg-surface"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1">Description (optional)</label>
            <input
              type="text"
              value={quickCourseDesc}
              onChange={(e) => setQuickCourseDesc(e.target.value)}
              placeholder="Textbook or semester scope"
              className="w-full px-3 py-2 bg-paper border border-hairline rounded-md text-sm text-ink focus:outline-none focus:border-cobalt-600 focus:bg-surface"
            />
          </div>
          <button
            type="submit"
            disabled={creatingCourse}
            className="inline-flex items-center gap-2 px-4 py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white text-sm font-semibold rounded-md transition disabled:opacity-50"
          >
            <Plus className="w-4 h-4" />
            {creatingCourse ? 'Creating...' : 'Create Course & Upload Book'}
          </button>
        </form>
      </div>
    );
  }

  const totalPages = documents.reduce((sum, d) => sum + (d.total_pages || 0), 0);
  const totalPassages = activeCourse?.chunk_count ?? documents.reduce((sum, d) => sum + d.chunk_count, 0);
  const hasContent = totalPassages > 0;

  return (
    <div className="space-y-8">
      {/* Editorial Course Header */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-6 border-b border-hairline">
        <div>
          <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">Course Overview</p>
          <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
            {activeCourse?.name}
          </h1>
          {activeCourse?.description && (
            <p className="text-sm text-ink-muted mt-1.5 max-w-2xl">{activeCourse.description}</p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <Link
            to="/courses?new=1"
            className="px-3.5 py-2 text-xs font-semibold border border-hairline bg-surface hover:bg-rail text-ink rounded-md transition"
          >
            + New Course
          </Link>
          <Link
            to="/topics"
            className="px-3.5 py-2 text-xs font-semibold border border-hairline bg-surface hover:bg-rail text-ink rounded-md transition"
          >
            Extracted Topics
          </Link>
          <Link
            to="/quiz"
            className="px-3.5 py-2 text-xs font-semibold bg-cobalt-700 hover:bg-cobalt-800 text-white rounded-md transition"
          >
            Start Practice Quiz
          </Link>
        </div>
      </div>

      {/* Academic Architecture Pipeline Strip */}
      <div className="bg-surface border border-hairline rounded-lg p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
        <div className="p-2.5 rounded bg-paper border border-hairline">
          <div className="font-mono text-[10.5px] text-cobalt-700 font-semibold uppercase">01 · Ingestion</div>
          <p className="text-ink font-medium mt-0.5">PyMuPDF &amp; Passage Chunking</p>
          <p className="text-ink-subtle mt-0.5">Extracts clean page text into 200-word overlapping chunks.</p>
        </div>
        <div className="p-2.5 rounded bg-paper border border-hairline">
          <div className="font-mono text-[10.5px] text-cobalt-700 font-semibold uppercase">02 · Clustering</div>
          <p className="text-ink font-medium mt-0.5">K-Means++ Topic Discovery</p>
          <p className="text-ink-subtle mt-0.5">Groups related passages and derives contrastive TF-IDF labels.</p>
        </div>
        <div className="p-2.5 rounded bg-paper border border-hairline">
          <div className="font-mono text-[10.5px] text-cobalt-700 font-semibold uppercase">03 · Assessment</div>
          <p className="text-ink font-medium mt-0.5">Extractive Book-Grounded MCQs</p>
          <p className="text-ink-subtle mt-0.5">Synthesizes verifiable questions directly from source text.</p>
        </div>
        <div className="p-2.5 rounded bg-paper border border-hairline">
          <div className="font-mono text-[10.5px] text-cobalt-700 font-semibold uppercase">04 · Learner Model</div>
          <p className="text-ink font-medium mt-0.5">Bayesian Knowledge Tracing</p>
          <p className="text-ink-subtle mt-0.5">Estimates latent mastery and ranks revision priorities.</p>
        </div>
      </div>

      {loadingDetails && (
        <div className="px-4 py-2.5 bg-cobalt-50 border border-cobalt-100 rounded-md text-xs text-cobalt-800 flex items-center gap-2">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-cobalt-700" />
          <span>Refreshing overview metrics and study queue for "{activeCourse?.name}"...</span>
        </div>
      )}

      {/* Compact Metrics Strip */}
      <div className="bg-surface border border-hairline rounded-lg grid grid-cols-2 sm:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-hairline">
        <div className="p-4">
          <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">Books &amp; Files</div>
          <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-ink">
            {documents.length}
          </div>
          <div className="text-xs text-ink-subtle mt-0.5">{totalPages} pages total</div>
        </div>
        <div className="p-4">
          <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">Passages</div>
          <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-ink">
            {totalPassages}
          </div>
          <div className="text-xs text-ink-subtle mt-0.5">Indexed chunks</div>
        </div>
        <div className="p-4">
          <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">Topics</div>
          <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-ink">
            {activeCourse?.topic_count || 0}
          </div>
          <div className="text-xs text-ink-subtle mt-0.5">Clustered groups</div>
        </div>
        <div className="p-4">
          <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">Quiz Bank</div>
          <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-ink">
            {activeCourse?.question_count ?? 0}
          </div>
          <div className="text-xs text-ink-subtle mt-0.5">Active questions</div>
        </div>
        <div className="p-4 col-span-2 sm:col-span-1">
          <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">Avg Mastery</div>
          <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-cobalt-700">
            {progress ? `${(progress.overall_mastery * 100).toFixed(0)}%` : '20%'}
          </div>
          <div className="text-xs text-ink-subtle mt-0.5">
            {progress && progress.total_questions_answered > 0
              ? `${progress.overall_accuracy.toFixed(0)}% quiz accuracy`
              : 'Prior estimate (no quiz yet)'}
          </div>
        </div>
      </div>

      {/* Main Asymmetric Workspace Split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Recommended Study Queue */}
        <section className="lg:col-span-7 bg-surface border border-hairline rounded-lg">
          <div className="px-5 py-4 border-b border-hairline flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-ink">Recommended Study Queue</h2>
              <p className="text-xs text-ink-subtle mt-0.5">
                {recs?.is_cold_start
                  ? 'Content-based starting order. Complete a quiz to personalize priorities.'
                  : 'Ranked by BKT mastery gap, predicted weakness, and practice recency.'}
              </p>
            </div>
            <Link
              to="/recommendations"
              className="text-xs font-medium text-cobalt-700 hover:underline inline-flex items-center gap-1 shrink-0"
            >
              Full plan <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          {loadingDetails && !recs ? (
            <div className="p-8 text-center text-sm text-ink-subtle">Loading recommendations...</div>
          ) : !hasContent || !recs || recs.recommendations.length === 0 ? (
            <div className="p-8 text-center space-y-3">
              <BookOpen className="w-8 h-8 text-ink-subtle mx-auto" />
              <p className="text-sm font-medium text-ink">No indexed study materials in this course yet</p>
              <p className="text-xs text-ink-subtle max-w-sm mx-auto">
                Upload a textbook PDF or lecture notes in the Library to automatically discover topics,
                extract quiz questions, and build your study queue.
              </p>
              <Link
                to="/courses"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white text-xs font-semibold rounded-md transition"
              >
                Go to Library &amp; Upload PDF
              </Link>
            </div>
          ) : (
            <div className="divide-y divide-hairline">
              {recs.recommendations.slice(0, 5).map((item) => {
                const samplePassage = item.suggested_passages[0];
                return (
                  <div key={item.topic_id} className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center gap-2.5">
                        <span className="font-mono text-xs font-semibold text-cobalt-700 bg-cobalt-50 px-1.5 py-0.5 rounded border border-cobalt-100">
                          #{item.priority_rank}
                        </span>
                        <h3 className="text-sm font-semibold text-ink truncate">{item.topic_label}</h3>
                      </div>
                      <p className="text-xs text-ink-muted">{item.primary_reason}</p>
                      {samplePassage && (
                        <button
                          type="button"
                          onClick={() => {
                            setReaderDocId(samplePassage.document_id);
                            setReaderPage(samplePassage.page_number);
                            setReaderSnippet(samplePassage.passage);
                          }}
                          className="text-[11px] text-cobalt-700 hover:underline font-mono inline-flex items-center gap-1"
                        >
                          Read excerpt: {samplePassage.document_title}
                          {samplePassage.page_number ? ` (p. ${samplePassage.page_number})` : ''}
                        </button>
                      )}
                    </div>

                    <div className="flex items-center gap-4 shrink-0">
                      <div className="text-right">
                        <div className="text-[10px] uppercase tracking-wider text-ink-subtle">Mastery</div>
                        <div className="text-sm font-mono font-semibold tabular-nums text-ink">
                          {(item.mastery_probability * 100).toFixed(0)}%
                        </div>
                      </div>
                      <Link
                        to={`/quiz?topicId=${item.topic_id}`}
                        className="px-3 py-1.5 text-xs font-semibold border border-hairline bg-paper hover:bg-rail text-ink rounded-md transition"
                      >
                        Practice
                      </Link>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Right: Course Books & Documents Shelf */}
        <section className="lg:col-span-5 bg-surface border border-hairline rounded-lg">
          <div className="px-5 py-4 border-b border-hairline flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-ink">Uploaded Materials</h2>
              <p className="text-xs text-ink-subtle mt-0.5">Books &amp; notes indexed in this course</p>
            </div>
            <Link to="/courses" className="text-xs font-medium text-cobalt-700 hover:underline">
              Manage
            </Link>
          </div>

          {documents.length === 0 ? (
            <div className="p-6 text-center text-xs text-ink-subtle">
              No PDFs or text files uploaded yet.
            </div>
          ) : (
            <div className="divide-y divide-hairline">
              {documents.map((doc) => (
                <div key={doc.id} className="p-4 space-y-2">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-2.5 min-w-0">
                      <FileText className="w-4 h-4 text-ink-subtle mt-0.5 shrink-0" />
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-ink truncate">{doc.original_filename}</p>
                        <p className="text-xs text-ink-subtle font-mono tabular-nums mt-0.5">
                          {doc.total_pages ? `${doc.total_pages} pp · ` : ''}
                          {doc.chunk_count} passages · {(doc.file_size_bytes / (1024 * 1024) >= 1
                            ? `${(doc.file_size_bytes / (1024 * 1024)).toFixed(1)} MB`
                            : `${(doc.file_size_bytes / 1024).toFixed(0)} KB`)}
                        </p>
                      </div>
                    </div>

                    {doc.processing_status === 'completed' && (
                      <button
                        type="button"
                        onClick={() => {
                          setReaderDocId(doc.id);
                          setReaderPage(1);
                          setReaderSnippet(undefined);
                        }}
                        className="text-xs font-medium text-cobalt-700 hover:underline shrink-0"
                      >
                        Read
                      </button>
                    )}
                  </div>

                  {(doc.processing_status === 'pending' || doc.processing_status === 'processing') && (
                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-[11px] text-amber-800">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="w-3 h-3 animate-spin" />
                          {doc.processing_stage || 'Processing...'}
                        </span>
                        <span className="font-mono">{doc.progress_pct}%</span>
                      </div>
                      <div className="w-full h-1.5 bg-rail rounded-full overflow-hidden">
                        <div
                          className="h-full bg-cobalt-600 transition-all duration-300"
                          style={{ width: `${Math.max(5, doc.progress_pct)}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {doc.processing_status === 'failed' && (
                    <div className="text-xs text-red-700 flex items-start gap-1.5 bg-red-50 border border-red-200 rounded p-2">
                      <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <span>{doc.error_message || 'Failed to process document.'}</span>
                    </div>
                  )}

                  {doc.processing_status === 'completed' && (
                    <div className="flex items-center gap-1.5 text-[11px] text-emerald-800">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>Indexed &amp; searchable</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <BookReaderDrawer
        key={`${readerDocId || 'none'}-${readerPage || 0}`}
        documentId={readerDocId}
        initialPage={readerPage}
        highlightSnippet={readerSnippet}
        onClose={() => setReaderDocId(null)}
      />
    </div>
  );
};
