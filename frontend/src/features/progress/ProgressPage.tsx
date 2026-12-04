import React, { useEffect, useState, useRef } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import { CourseProgressOverview } from '../../types';
import { Loader2, Info } from 'lucide-react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';

export const ProgressPage: React.FC = () => {
  const { activeCourse } = useCourses();
  const loadSeqRef = useRef(0);
  const [progress, setProgress] = useState<CourseProgressOverview | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const seq = ++loadSeqRef.current;
    setProgress(null);
    if (!activeCourse?.id) {
      setLoading(false);
      return;
    }
    setLoading(true);
    api
      .get<CourseProgressOverview>(`/courses/${activeCourse.id}/progress`)
      .then((res) => {
        if (seq === loadSeqRef.current) {
          setProgress(res.data);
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
        <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">Learning Analytics</p>
        <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
          Topic Mastery &amp; Practice History
        </h1>
        <p className="text-sm text-ink-muted mt-1">
          Mastery estimates are updated via Bayesian Knowledge Tracing after every submitted quiz answer.
          Values reflect probabilistic practice estimates, not fixed grades.
        </p>
      </div>

      {loading ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-2.5">
          <Loader2 className="w-6 h-6 animate-spin text-cobalt-700 mx-auto" />
          <p className="text-sm font-semibold text-ink">
            Computing BKT mastery analytics for "{activeCourse?.name}"...
          </p>
          <p className="text-xs text-ink-subtle">
            Evaluating recorded quiz responses and sequential mastery trajectory.
          </p>
        </div>
      ) : !progress ? (
        <div className="bg-surface border border-hairline rounded-lg p-10 text-center text-sm text-ink-subtle">
          Select or create a course to view progress.
        </div>
      ) : (
        <>
          {/* Compact KPI Strip */}
          <div className="bg-surface border border-hairline rounded-lg grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 sm:divide-x divide-hairline">
            <div className="p-4">
              <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">
                Overall Course Mastery
              </div>
              <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-cobalt-700">
                {(progress.overall_mastery * 100).toFixed(1)}%
              </div>
              <div className="text-xs text-ink-subtle mt-0.5">Mean BKT across topics</div>
            </div>

            <div className="p-4">
              <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">
                Quiz Sessions
              </div>
              <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-ink">
                {progress.total_quizzes_taken}
              </div>
              <div className="text-xs text-ink-subtle mt-0.5">Sessions recorded</div>
            </div>

            <div className="p-4">
              <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">
                Questions Answered
              </div>
              <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-ink">
                {progress.total_questions_answered}
              </div>
              <div className="text-xs text-ink-subtle mt-0.5">Total attempts</div>
            </div>

            <div className="p-4">
              <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider">
                Quiz Accuracy
              </div>
              <div className="mt-1 text-2xl font-semibold font-mono tabular-nums text-emerald-700">
                {progress.overall_accuracy.toFixed(1)}%
              </div>
              <div className="text-xs text-ink-subtle mt-0.5">
                {progress.weakness_model_status?.startsWith('trained_')
                  ? `Classifier active (${progress.weakness_model_status.replace('trained_', '')})`
                  : 'Weakness model: prior mode (<20 answers)'}
              </div>
            </div>
          </div>

          {/* Topic Breakdown Table */}
          <section className="bg-surface border border-hairline rounded-lg overflow-hidden">
            <div className="px-5 py-4 border-b border-hairline flex items-center justify-between">
              <h2 className="text-base font-semibold text-ink">Topic Mastery Breakdown</h2>
              <Link to="/quiz" className="text-xs font-semibold text-cobalt-700 hover:underline">
                Take Practice Quiz →
              </Link>
            </div>

            {progress.topics_state.length === 0 ? (
              <div className="p-8 text-center text-sm text-ink-subtle">
                No topics discovered yet. Upload course documents in the Library first.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-hairline bg-paper text-[11px] uppercase tracking-wider text-ink-subtle">
                      <th className="py-2.5 px-5 font-semibold">Topic</th>
                      <th className="py-2.5 px-4 font-semibold">Attempts</th>
                      <th className="py-2.5 px-4 font-semibold">Accuracy</th>
                      <th className="py-2.5 px-4 font-semibold">Mastery Estimate</th>
                      <th className="py-2.5 px-5 font-semibold text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline">
                    {progress.topics_state.map((t) => {
                      const accPct =
                        t.total_attempts > 0
                          ? `${((t.correct_attempts / t.total_attempts) * 100).toFixed(0)}%`
                          : '—';
                      return (
                        <tr key={t.topic_id} className="hover:bg-paper/60">
                          <td className="py-3 px-5">
                            <div className="font-medium text-ink">{t.topic_label}</div>
                            {t.last_practiced_at && (
                              <div className="text-[11px] text-ink-subtle">
                                Last practiced {new Date(t.last_practiced_at).toLocaleDateString()}
                              </div>
                            )}
                          </td>
                          <td className="py-3 px-4 font-mono text-xs text-ink-muted tabular-nums">
                            {t.correct_attempts}/{t.total_attempts}
                          </td>
                          <td className="py-3 px-4 font-mono text-xs text-ink-muted tabular-nums">
                            {accPct}
                          </td>
                          <td className="py-3 px-4">
                            <div className="flex items-center gap-3">
                              <div className="w-28 bg-rail h-2 rounded-full overflow-hidden">
                                <div
                                  className="bg-cobalt-700 h-full rounded-full transition-all duration-300"
                                  style={{ width: `${Math.round(t.mastery_probability * 100)}%` }}
                                />
                              </div>
                              <span className="font-mono text-xs font-semibold text-ink tabular-nums">
                                {(t.mastery_probability * 100).toFixed(0)}%
                              </span>
                            </div>
                          </td>
                          <td className="py-3 px-5 text-right">
                            <Link
                              to={`/quiz?topicId=${t.topic_id}`}
                              className="text-xs font-medium text-cobalt-700 hover:underline"
                            >
                              Quiz
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Timeline Chart */}
          <section className="bg-surface border border-hairline rounded-lg p-6">
            <h2 className="text-base font-semibold text-ink">Mastery Trajectory Over Time</h2>
            <p className="text-xs text-ink-subtle mt-0.5 mb-5">
              Sequential BKT mastery probability progression across recorded quiz attempts.
            </p>

            {progress.mastery_timeline.length === 0 ? (
              <div className="py-12 text-center text-sm text-ink-subtle bg-paper rounded-md border border-hairline">
                No quiz attempts recorded yet. Complete a practice quiz to chart your mastery progression.
              </div>
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart
                    data={progress.mastery_timeline.map((pt, i) => ({
                      attempt: i + 1,
                      mastery: Math.round(pt.mastery * 100),
                      topic: pt.topic_label,
                      outcome: pt.is_correct ? 'Correct' : 'Incorrect',
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4E1D8" />
                    <XAxis
                      dataKey="attempt"
                      stroke="#71717A"
                      tick={{ fontSize: 11 }}
                      label={{ value: 'Attempt #', position: 'insideBottom', offset: -2, fontSize: 11, fill: '#71717A' }}
                    />
                    <YAxis stroke="#71717A" domain={[0, 100]} tick={{ fontSize: 11 }} unit="%" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderColor: '#E4E1D8',
                        borderRadius: '6px',
                        fontSize: '12px',
                        color: '#18181B',
                      }}
                      formatter={(value) => [`${value}%`, 'Mastery']}
                      labelFormatter={(label, payload) => {
                        const row = payload?.[0]?.payload;
                        return row ? `Attempt #${label} · ${row.topic} (${row.outcome})` : `Attempt #${label}`;
                      }}
                    />
                    <Line
                      type="monotone"
                      dataKey="mastery"
                      stroke="#1E40AF"
                      strokeWidth={2}
                      dot={{ fill: '#1E40AF', r: 3.5 }}
                      activeDot={{ r: 5 }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </section>

          <div className="p-3.5 rounded-md bg-paper border border-hairline text-xs text-ink-muted flex items-start gap-2.5">
            <Info className="w-4 h-4 text-cobalt-700 shrink-0 mt-0.5" />
            <div>
              <strong className="text-ink">Learner Modeling Formula:</strong> Bayesian Knowledge Tracing updates
              mastery <span className="font-mono">P(L_t | obs)</span> after each response using Bayes&apos; rule
              and learning transition <span className="font-mono">P(T)=0.15</span>. Once{' '}
              <span className="font-mono">&ge;20</span> attempts exist across correct and incorrect outcomes, a
              leak-free supervised classifier (Logistic Regression / Random Forest) estimates next-attempt error
              probability.
            </div>
          </div>
        </>
      )}
    </div>
  );
};
