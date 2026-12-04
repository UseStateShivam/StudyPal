import React, { useEffect, useState, useRef } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import { RecommendationResponse } from '../../types';
import { BookReaderDrawer } from '../../components/BookReaderDrawer';
import { BookOpen, HelpCircle, Info, CheckCircle2, Loader2 } from 'lucide-react';

export const RecommendationsPage: React.FC = () => {
  const { activeCourse } = useCourses();
  const loadSeqRef = useRef(0);
  const [data, setData] = useState<RecommendationResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const [readerDocId, setReaderDocId] = useState<string | null>(null);
  const [readerPage, setReaderPage] = useState<number | undefined>(undefined);
  const [readerSnippet, setReaderSnippet] = useState<string | undefined>(undefined);

  useEffect(() => {
    const seq = ++loadSeqRef.current;
    setData(null);
    if (!activeCourse?.id) {
      setLoading(false);
      return;
    }
    setLoading(true);
    api
      .get<RecommendationResponse>(`/courses/${activeCourse.id}/recommendations`)
      .then((res) => {
        if (seq === loadSeqRef.current) {
          setData(res.data);
        }
      })
      .catch(console.error)
      .finally(() => {
        if (seq === loadSeqRef.current) {
          setLoading(false);
        }
      });
  }, [activeCourse?.id]);

  return (
    <div className="space-y-6">
      <div className="pb-5 border-b border-hairline">
        <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">Revision Plan</p>
        <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
          Prioritized Topics &amp; Supporting Book Passages
        </h1>
        <p className="text-sm text-ink-muted mt-1">
          Topics are ranked using BKT mastery gap, predicted error likelihood, and practice recency,
          with direct citations to your uploaded material.
        </p>
      </div>

      {loading ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-2.5">
          <Loader2 className="w-6 h-6 animate-spin text-cobalt-700 mx-auto" />
          <p className="text-sm font-semibold text-ink">
            Computing revision priorities for "{activeCourse?.name}"...
          </p>
          <p className="text-xs text-ink-subtle">
            Evaluating BKT mastery gaps, predicted topic weakness, and practice recency.
          </p>
        </div>
      ) : !data || data.recommendations.length === 0 ? (
        <div className="bg-surface border border-hairline rounded-lg p-10 text-center space-y-3">
          <p className="text-sm font-medium text-ink">No revision plan available yet</p>
          <p className="text-xs text-ink-subtle">
            Upload a book or lecture notes in the Library to discover topics and build a study plan.
          </p>
          <Link
            to="/courses"
            className="inline-flex items-center px-3.5 py-2 bg-cobalt-700 text-white text-xs font-semibold rounded-md hover:bg-cobalt-800"
          >
            Go to Library
          </Link>
        </div>
      ) : (
        <>
          {/* Mode Status Strip */}
          <div className="bg-surface border border-hairline rounded-lg px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
            <div className="text-xs text-ink-muted">
              <strong className="text-ink font-semibold capitalize">{data.recommendation_mode}</strong>{' '}
              ranking active
              {data.weakness_model_status?.startsWith('trained_') && (
                <span className="ml-2 font-mono text-ink-subtle">
                  · Classifier: {data.weakness_model_status.replace('trained_', '')}
                </span>
              )}
            </div>

            {data.is_cold_start ? (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-800 bg-amber-50 border border-amber-200 px-3 py-1 rounded-full">
                <Info className="w-3.5 h-3.5" />
                Cold-start: complete a quiz to personalize priorities
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-800 bg-emerald-50 border border-emerald-200 px-3 py-1 rounded-full">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Personalized from your quiz history
              </span>
            )}
          </div>

          {/* Ranked Topic List */}
          <div className="space-y-4">
            {data.recommendations.map((item) => (
              <article
                key={item.topic_id}
                className="bg-surface border border-hairline rounded-lg p-6 space-y-4"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-hairline">
                  <div className="flex items-start gap-3">
                    <span className="w-7 h-7 rounded-md bg-cobalt-50 border border-cobalt-100 text-cobalt-700 font-mono font-semibold text-xs flex items-center justify-center shrink-0 mt-0.5">
                      #{item.priority_rank}
                    </span>
                    <div>
                      <h2 className="font-serif text-xl font-medium text-ink">{item.topic_label}</h2>
                      <p className="text-xs text-ink-muted mt-0.5">{item.primary_reason}</p>
                    </div>
                  </div>

                  <div className="flex items-center gap-4 shrink-0">
                    <div className="text-right">
                      <div className="text-[10px] uppercase tracking-wider text-ink-subtle">Priority</div>
                      <div className="font-mono text-sm font-semibold text-amber-700 tabular-nums">
                        {item.revision_score.toFixed(2)}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-[10px] uppercase tracking-wider text-ink-subtle">Mastery</div>
                      <div className="font-mono text-sm font-semibold text-cobalt-700 tabular-nums">
                        {(item.mastery_probability * 100).toFixed(0)}%
                      </div>
                    </div>
                    <Link
                      to={`/quiz?topicId=${item.topic_id}`}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white text-xs font-semibold rounded-md transition"
                    >
                      <HelpCircle className="w-3.5 h-3.5" />
                      Quiz Topic
                    </Link>
                  </div>
                </div>

                {item.suggested_passages.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle flex items-center gap-1.5">
                      <BookOpen className="w-3.5 h-3.5 text-cobalt-700" />
                      Suggested Passages to Review
                    </div>
                    <div className="grid grid-cols-1 gap-2.5">
                      {item.suggested_passages.map((p, idx) => (
                        <div
                          key={p.chunk_id || idx}
                          className="p-3.5 bg-paper border border-hairline rounded-md space-y-1.5"
                        >
                          <div className="flex items-center justify-between text-[11px] font-mono text-ink-subtle">
                            <span>
                              {p.document_title}
                              {p.page_number ? ` · Page ${p.page_number}` : ''}
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                setReaderDocId(p.document_id);
                                setReaderPage(p.page_number);
                                setReaderSnippet(p.passage);
                              }}
                              className="text-cobalt-700 hover:underline font-sans font-medium"
                            >
                              Open in reader
                            </button>
                          </div>
                          <p className="font-serif text-[15px] leading-relaxed text-ink">
                            "{p.passage}"
                          </p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="pt-2 border-t border-hairline flex flex-wrap gap-x-5 gap-y-1 text-[11px] font-mono text-ink-subtle">
                  <span>Weight breakdown:</span>
                  <span>Mastery gap: {item.contributing_scores.mastery_weight_contrib}</span>
                  <span>Weakness: {item.contributing_scores.weakness_weight_contrib}</span>
                  <span>Recency: {item.contributing_scores.recency_weight_contrib}</span>
                </div>
              </article>
            ))}
          </div>

          <div className="p-3.5 rounded-md bg-paper border border-hairline text-xs text-ink-muted flex items-start gap-2.5">
            <Info className="w-4 h-4 text-cobalt-700 shrink-0 mt-0.5" />
            <div>
              <strong className="text-ink">Explainable Ranking Formula:</strong> Revision priority is computed as{' '}
              <span className="font-mono">0.5·(1 − Mastery) + 0.3·WeaknessProb + 0.2·RecencyFactor</span>,
              where <span className="font-mono">RecencyFactor = min(1.0, hours_since_practice / 72)</span>.
              Prior to quiz attempts, topics start in transparent cold-start order.
            </div>
          </div>
        </>
      )}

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
