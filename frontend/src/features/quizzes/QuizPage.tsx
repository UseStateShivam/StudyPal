import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, getApiErrorMessage } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import {
  TopicItem,
  DocumentItem,
  QuizSession,
  QuizAnswerResult,
  QuizHistoryItem,
  QuizGenerateResult,
} from '../../types';
import {
  CheckCircle2,
  XCircle,
  ArrowRight,
  RotateCcw,
  RefreshCw,
  Clock,
  Layers,
  Loader2,
  Info,
} from 'lucide-react';

const OPTION_LETTERS = ['A', 'B', 'C', 'D', 'E', 'F'];

export const QuizPage: React.FC = () => {
  const { activeCourse, refreshCourses } = useCourses();
  const [searchParams] = useSearchParams();
  const urlTopicId = searchParams.get('topicId') || '';
  const loadSeqRef = useRef(0);

  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [history, setHistory] = useState<QuizHistoryItem[]>([]);
  const [selectedTopicId, setSelectedTopicId] = useState<string>(urlTopicId);
  const [questionCount, setQuestionCount] = useState<number>(5);

  const [session, setSession] = useState<QuizSession | null>(null);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [answerResult, setAnswerResult] = useState<QuizAnswerResult | null>(null);
  const [isCompleted, setIsCompleted] = useState(false);
  const [scoreSummary, setScoreSummary] = useState<{
    total: number;
    correct: number;
    scorePct: number;
    topicUpdates: Record<string, number>;
  } | null>(null);

  const [loadingSetup, setLoadingSetup] = useState(false);
  const [loading, setLoading] = useState(false);
  const [submittingAnswer, setSubmittingAnswer] = useState(false);
  const [completingSession, setCompletingSession] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (urlTopicId) {
      setSelectedTopicId(urlTopicId);
    }
  }, [urlTopicId]);

  const loadQuizSetupData = useCallback(
    async (courseId: string) => {
      const seq = ++loadSeqRef.current;
      setLoadingSetup(true);
      try {
        const [tRes, hRes, dRes] = await Promise.all([
          api.get<TopicItem[]>(`/courses/${courseId}/topics`),
          api.get<QuizHistoryItem[]>(`/courses/${courseId}/quiz-history`),
          api.get<DocumentItem[]>(`/courses/${courseId}/documents`),
        ]);
        if (seq !== loadSeqRef.current) return;

        setTopics(tRes.data);
        setHistory(hRes.data);
        setDocs(dRes.data);
        if (urlTopicId && tRes.data.some((t) => t.id === urlTopicId)) {
          setSelectedTopicId(urlTopicId);
        } else {
          setSelectedTopicId((prev) => (tRes.data.some((t) => t.id === prev) ? prev : ''));
        }
      } catch (e) {
        console.error(e);
      } finally {
        if (seq === loadSeqRef.current) {
          setLoadingSetup(false);
        }
      }
    },
    [urlTopicId]
  );

  useEffect(() => {
    // Clear stale previous-course state immediately when switching courses
    setTopics([]);
    setDocs([]);
    setHistory([]);
    setSession(null);
    setIsCompleted(false);
    setScoreSummary(null);
    setError(null);
    setNotice(null);
    if (activeCourse?.id) {
      loadQuizSetupData(activeCourse.id);
    } else {
      loadSeqRef.current++;
      setLoadingSetup(false);
    }
  }, [activeCourse?.id, loadQuizSetupData]);

  const hasBusyDocs = docs.some(
    (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
  );

  useEffect(() => {
    if (!activeCourse?.id || !hasBusyDocs) return;
    const timer = setInterval(async () => {
      try {
        const dRes = await api.get<DocumentItem[]>(`/courses/${activeCourse.id}/documents`);
        setDocs(dRes.data);
        const stillBusy = dRes.data.some(
          (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
        );
        if (!stillBusy) {
          await refreshCourses(activeCourse.id);
          await loadQuizSetupData(activeCourse.id);
        }
      } catch (e) {
        console.error(e);
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [activeCourse?.id, hasBusyDocs, refreshCourses, loadQuizSetupData]);

  const handleGenerateQuestions = async () => {
    if (!activeCourse) return;
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.post<QuizGenerateResult>(`/courses/${activeCourse.id}/quizzes/generate`, {
        topic_id: selectedTopicId || undefined,
        questions_per_topic: 6,
      });
      setNotice(
        `Extracted ${res.data.generated_count} additional MCQs from source passages (${res.data.total_active_questions} active questions in course bank).`
      );
      await loadQuizSetupData(activeCourse.id);
      await refreshCourses(activeCourse.id);
    } catch (err) {
      setError(getApiErrorMessage(err, 'Could not generate quiz questions.'));
    } finally {
      setGenerating(false);
    }
  };

  const handleStartQuiz = async () => {
    if (!activeCourse) return;
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.post<QuizSession>(`/courses/${activeCourse.id}/quizzes/sessions`, {
        topic_id: selectedTopicId || undefined,
        question_count: questionCount,
      });
      setSession(res.data);
      setCurrentIdx(0);
      setSelectedOption(null);
      setAnswerResult(null);
      setIsCompleted(false);
      setScoreSummary(null);
    } catch (err) {
      setError(getApiErrorMessage(err, 'Could not start quiz session.'));
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitAnswer = async () => {
    if (!session || selectedOption === null || submittingAnswer) return;
    const currentQ = session.questions[currentIdx];
    setSubmittingAnswer(true);
    setError(null);
    try {
      const res = await api.post<QuizAnswerResult>(`/quiz-sessions/${session.session_id}/answers`, {
        question_id: currentQ.id,
        selected_option_index: selectedOption,
      });
      setAnswerResult(res.data);
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to submit answer.'));
    } finally {
      setSubmittingAnswer(false);
    }
  };

  const handleNextQuestion = async () => {
    if (!session || completingSession) return;
    if (currentIdx + 1 < session.questions.length) {
      setCurrentIdx(currentIdx + 1);
      setSelectedOption(null);
      setAnswerResult(null);
    } else {
      setCompletingSession(true);
      try {
        const res = await api.post(`/quiz-sessions/${session.session_id}/submit`);
        setScoreSummary({
          total: res.data.total_questions,
          correct: res.data.correct_answers,
          scorePct: res.data.score_percentage,
          topicUpdates: res.data.topic_mastery_updates || {},
        });
        setIsCompleted(true);
        if (activeCourse) {
          await loadQuizSetupData(activeCourse.id);
          await refreshCourses(activeCourse.id);
        }
      } catch (err) {
        setError(getApiErrorMessage(err, 'Failed to finalize quiz session.'));
      } finally {
        setCompletingSession(false);
      }
    }
  };

  // Active Session Completion Screen
  if (session && isCompleted && scoreSummary) {
    return (
      <div className="max-w-2xl mx-auto py-8">
        <div className="bg-surface border border-hairline rounded-lg p-8 space-y-6">
          <div className="pb-5 border-b border-hairline">
            <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">
              Assessment Complete · BKT Posterior Updated
            </p>
            <h1 className="font-serif text-3xl font-medium text-ink mt-1">
              Score: {scoreSummary.correct} / {scoreSummary.total} ({scoreSummary.scorePct.toFixed(0)}%)
            </h1>
            <p className="text-sm text-ink-muted mt-1">
              Bayesian Knowledge Tracing mastery probabilities have been updated from your observed responses.
            </p>
          </div>

          {Object.keys(scoreSummary.topicUpdates).length > 0 && (
            <div className="space-y-2.5">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-subtle">
                Updated Topic Mastery Estimates
              </h2>
              <div className="divide-y divide-hairline border border-hairline rounded-md">
                {Object.entries(scoreSummary.topicUpdates).map(([tid, val]) => {
                  const tLabel = topics.find((t) => t.id === tid)?.label || 'Topic';
                  return (
                    <div key={tid} className="px-4 py-2.5 flex items-center justify-between text-sm">
                      <span className="font-medium text-ink">{tLabel}</span>
                      <span className="font-mono font-semibold text-cobalt-700">
                        {(val * 100).toFixed(1)}%
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <button
              type="button"
              onClick={() => setSession(null)}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white text-xs font-semibold rounded-md transition"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              New Quiz Session
            </button>
            <Link
              to="/topics"
              className="px-4 py-2 border border-hairline bg-paper hover:bg-rail text-ink text-xs font-semibold rounded-md transition"
            >
              Review Extracted Topics
            </Link>
            <Link
              to="/progress"
              className="px-4 py-2 border border-hairline bg-paper hover:bg-rail text-ink text-xs font-semibold rounded-md transition"
            >
              View Mastery Progress
            </Link>
          </div>
        </div>
      </div>
    );
  }

  // Active Quiz Question Runner
  if (session) {
    const currentQ = session.questions[currentIdx];

    return (
      <div className="max-w-2xl mx-auto space-y-5">
        <div className="flex items-center justify-between text-xs font-mono text-ink-subtle">
          <span>
            Question {currentIdx + 1} of {session.total_questions}
            {currentQ.topic_label ? ` · ${currentQ.topic_label}` : ''}
          </span>
          <div className="flex items-center gap-2">
            <span className="px-2 py-0.5 bg-surface border border-hairline rounded text-ink-muted capitalize">
              {currentQ.difficulty}
            </span>
            <span className="px-2 py-0.5 bg-paper border border-hairline rounded text-ink-subtle">
              {currentQ.provenance === 'extracted' ? 'Book-Extracted' : 'Curated'}
            </span>
          </div>
        </div>

        <div className="w-full bg-rail h-1.5 rounded-full overflow-hidden">
          <div
            className="bg-cobalt-700 h-full transition-all duration-300"
            style={{ width: `${((currentIdx + 1) / session.total_questions) * 100}%` }}
          />
        </div>

        {error && (
          <div className="p-3 bg-red-50 border border-red-200 rounded-md text-xs text-red-800">
            {error}
          </div>
        )}

        <div className="bg-surface border border-hairline rounded-lg p-6 sm:p-8 space-y-6">
          <h2 className="font-serif text-xl font-medium text-ink leading-relaxed">
            {currentQ.question_text}
          </h2>

          <div className="space-y-2.5">
            {currentQ.options.map((opt, i) => {
              const isSelected = selectedOption === i;
              let style = 'border-hairline bg-paper/50 hover:bg-paper text-ink';
              if (answerResult) {
                if (i === answerResult.correct_option_index) {
                  style = 'border-emerald-600 bg-emerald-50 text-emerald-950';
                } else if (isSelected && !answerResult.is_correct) {
                  style = 'border-red-600 bg-red-50 text-red-950';
                } else {
                  style = 'border-hairline bg-surface text-ink-subtle opacity-70';
                }
              } else if (isSelected) {
                style = 'border-cobalt-700 bg-cobalt-50/70 text-ink ring-1 ring-cobalt-700';
              }

              return (
                <button
                  key={i}
                  type="button"
                  disabled={Boolean(answerResult) || submittingAnswer}
                  onClick={() => setSelectedOption(i)}
                  className={`w-full text-left p-3.5 rounded-md border text-sm transition flex items-center justify-between gap-3 ${style}`}
                >
                  <div className="flex items-start gap-3">
                    <span className="font-mono text-xs font-semibold px-1.5 py-0.5 rounded bg-surface border border-hairline text-ink-muted shrink-0">
                      {OPTION_LETTERS[i] || i + 1}
                    </span>
                    <span className="leading-snug">{opt}</span>
                  </div>

                  {answerResult && i === answerResult.correct_option_index && (
                    <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
                  )}
                  {answerResult && isSelected && !answerResult.is_correct && (
                    <XCircle className="w-4 h-4 text-red-700 shrink-0" />
                  )}
                </button>
              );
            })}
          </div>

          {answerResult && (
            <div
              className={`p-4 rounded-md border text-xs space-y-1.5 ${
                answerResult.is_correct
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-950'
                  : 'bg-red-50 border-red-200 text-red-950'
              }`}
            >
              <div className="flex items-center justify-between font-semibold">
                <span>{answerResult.feedback}</span>
                <span className="font-mono">
                  Updated BKT Mastery: {(answerResult.updated_mastery_probability * 100).toFixed(1)}%
                </span>
              </div>
              {answerResult.explanation && (
                <p className="text-ink-muted leading-relaxed">{answerResult.explanation}</p>
              )}
            </div>
          )}

          <div className="flex items-center justify-between pt-2 border-t border-hairline">
            <button
              type="button"
              onClick={() => setSession(null)}
              className="text-xs text-ink-subtle hover:text-ink"
            >
              Exit quiz
            </button>

            {!answerResult ? (
              <button
                type="button"
                onClick={handleSubmitAnswer}
                disabled={selectedOption === null || submittingAnswer}
                className="px-5 py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white font-semibold text-sm rounded-md transition disabled:opacity-40"
              >
                {submittingAnswer ? 'Evaluating...' : 'Check Answer'}
              </button>
            ) : (
              <button
                type="button"
                onClick={handleNextQuestion}
                disabled={completingSession}
                className="inline-flex items-center gap-1.5 px-5 py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white font-semibold text-sm rounded-md transition disabled:opacity-50"
              >
                {completingSession
                  ? 'Finalizing...'
                  : currentIdx + 1 < session.total_questions
                  ? 'Next Question'
                  : 'Finish & View Score'}
                <ArrowRight className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  // Setup & History View
  const hasReadyDocs = docs.some((d) => d.processing_status === 'completed');
  const hasContent = topics.length > 0 || hasReadyDocs;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-hairline">
        <div>
          <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">
            Step 3 · Formative Assessment &amp; Knowledge Tracing
          </p>
          <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
            {activeCourse ? `${activeCourse.name} — Practice Quizzes` : 'Practice Quizzes'}
          </h1>
          <p className="text-sm text-ink-muted mt-1 max-w-2xl">
            Multiple-choice questions are deterministically extracted from your uploaded course documents with
            exact page citations. Each answer updates topic mastery using Bayesian Knowledge Tracing (BKT).
          </p>
        </div>

        {topics.length > 0 && !loadingSetup && (
          <Link
            to="/topics"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-hairline bg-surface hover:bg-rail text-ink rounded-md transition shrink-0"
          >
            <Layers className="w-3.5 h-3.5 text-cobalt-700" />
            Extracted Topics
          </Link>
        )}
      </div>

      {hasBusyDocs && (
        <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
            <Clock className="w-4 h-4 animate-spin text-amber-700" />
            <span>Indexing PDFs and extracting quiz questions...</span>
          </div>
          {docs
            .filter((d) => d.processing_status === 'pending' || d.processing_status === 'processing')
            .map((d) => (
              <div key={d.id} className="space-y-1">
                <div className="flex items-center justify-between text-xs text-amber-900">
                  <span className="truncate">{d.original_filename}</span>
                  <span className="font-mono">
                    {d.processing_stage || 'Processing...'} ({d.progress_pct}%)
                  </span>
                </div>
                <div className="w-full h-1.5 bg-amber-100 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-cobalt-700 transition-all duration-300"
                    style={{ width: `${Math.max(5, d.progress_pct)}%` }}
                  />
                </div>
              </div>
            ))}
        </div>
      )}

      {!activeCourse ? (
        <div className="bg-surface border border-hairline rounded-lg p-10 text-center space-y-3">
          <p className="text-sm font-medium text-ink">Create or select a course first</p>
          <Link
            to="/courses"
            className="inline-flex items-center px-3.5 py-2 bg-cobalt-700 text-white text-xs font-semibold rounded-md hover:bg-cobalt-800"
          >
            Go to Courses &amp; PDFs
          </Link>
        </div>
      ) : loadingSetup ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-2.5">
          <Loader2 className="w-6 h-6 animate-spin text-cobalt-700 mx-auto" />
          <p className="text-sm font-semibold text-ink">
            Loading quiz bank and attempt history for "{activeCourse.name}"...
          </p>
          <p className="text-xs text-ink-subtle">
            Synchronizing topics, active questions, and prior quiz sessions from the database.
          </p>
        </div>
      ) : !hasContent && !hasBusyDocs ? (
        <div className="bg-surface border border-hairline rounded-lg p-10 text-center space-y-3">
          <p className="text-sm font-medium text-ink">No indexed documents found in {activeCourse.name}</p>
          <p className="text-xs text-ink-subtle">
            Upload one or more PDFs in Courses &amp; PDFs first — topics and quiz questions will be extracted automatically.
          </p>
          <Link
            to="/courses"
            className="inline-flex items-center px-3.5 py-2 bg-cobalt-700 text-white text-xs font-semibold rounded-md hover:bg-cobalt-800"
          >
            Upload PDFs
          </Link>
        </div>
      ) : hasContent ? (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            {/* Quiz Launcher */}
            <div className="lg:col-span-6 bg-surface border border-hairline rounded-lg p-6 space-y-5">
              <h2 className="text-base font-semibold text-ink">Configure Assessment Session</h2>

              {error && (
                <div className="p-3 bg-red-50 border border-red-200 rounded-md text-xs text-red-800">
                  {error}
                </div>
              )}
              {notice && (
                <div className="p-3 bg-cobalt-50 border border-cobalt-100 rounded-md text-xs text-cobalt-800">
                  {notice}
                </div>
              )}

              <div className="space-y-4">
                <div>
                  <label htmlFor="quiz-topic-select" className="block text-xs font-medium text-ink-muted mb-1.5">
                    Topic Scope
                  </label>
                  <select
                    id="quiz-topic-select"
                    value={selectedTopicId}
                    onChange={(e) => setSelectedTopicId(e.target.value)}
                    className="w-full px-3 py-2 bg-paper border border-hairline rounded-md text-sm text-ink focus:outline-none focus:border-cobalt-600"
                  >
                    <option value="">All Extracted Topics (Mixed Review)</option>
                    {topics.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.label} ({t.question_count ?? 0} questions)
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-ink-muted mb-1.5">
                    Number of Questions
                  </label>
                  <div className="flex gap-2">
                    {[5, 10, 15].map((n) => (
                      <button
                        key={n}
                        type="button"
                        onClick={() => setQuestionCount(n)}
                        className={`px-4 py-1.5 rounded-md text-xs font-mono font-semibold border transition ${
                          questionCount === n
                            ? 'bg-cobalt-700 text-white border-cobalt-700'
                            : 'bg-paper text-ink-muted border-hairline hover:text-ink'
                        }`}
                      >
                        {n} Qs
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div className="pt-2 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={handleStartQuiz}
                  disabled={loading}
                  className="inline-flex items-center gap-2 px-5 py-2.5 bg-cobalt-700 hover:bg-cobalt-800 text-white text-sm font-semibold rounded-md transition disabled:opacity-50"
                >
                  {loading && <Loader2 className="w-4 h-4 animate-spin" />}
                  {loading ? 'Preparing Quiz Session...' : 'Start Quiz'}
                </button>

                <button
                  type="button"
                  onClick={handleGenerateQuestions}
                  disabled={generating}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2.5 border border-hairline bg-paper hover:bg-rail text-ink text-xs font-medium rounded-md transition disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${generating ? 'animate-spin' : ''}`} />
                  {generating ? 'Extracting...' : 'Generate More from PDFs'}
                </button>
              </div>
            </div>

            {/* Quiz History */}
            <div className="lg:col-span-6 bg-surface border border-hairline rounded-lg overflow-hidden">
              <div className="px-5 py-4 border-b border-hairline">
                <h2 className="text-base font-semibold text-ink">Recorded Quiz Sessions</h2>
                <p className="text-xs text-ink-subtle mt-0.5">Attempt history in {activeCourse.name}</p>
              </div>

              {history.length === 0 ? (
                <div className="p-8 text-center text-xs text-ink-subtle">
                  No quizzes taken in this course yet. Start your first session on the left.
                </div>
              ) : (
                <div className="divide-y divide-hairline">
                  {history.map((h) => (
                    <div key={h.session_id} className="px-5 py-3.5 flex items-center justify-between gap-4">
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-ink truncate">{h.topic_label}</p>
                        <p className="text-[11px] font-mono text-ink-subtle mt-0.5">
                          {new Date(h.started_at).toLocaleDateString()} · {h.is_completed ? 'Completed' : 'In progress'}
                        </p>
                      </div>
                      <div className="text-right shrink-0">
                        <span className="font-mono text-sm font-semibold text-ink tabular-nums">
                          {h.correct_answers}/{h.total_questions}
                        </span>
                        <span className="ml-2 font-mono text-xs text-ink-subtle">
                          ({h.score_percentage.toFixed(0)}%)
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="p-3.5 rounded-md bg-paper border border-hairline text-xs text-ink-muted flex items-start gap-2.5">
            <Info className="w-4 h-4 text-cobalt-700 shrink-0 mt-0.5" />
            <div>
              <strong className="text-ink">Assessment &amp; Mastery Model:</strong> MCQs are extracted via
              definitional pattern matching and TF-IDF contextual cloze masking (zero generative AI). Each
              answer updates skill mastery via Bayesian Knowledge Tracing with parameters{' '}
              <span className="font-mono">P(L0)=0.20, P(T)=0.15, P(G)=0.25, P(S)=0.10</span>.
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
};
