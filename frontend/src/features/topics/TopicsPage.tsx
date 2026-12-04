import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import { api, getApiErrorMessage } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import { TopicItem, TopicRelatedContent, ReclusterResult, DocumentItem } from '../../types';
import { BookReaderDrawer } from '../../components/BookReaderDrawer';
import {
  Edit2,
  Check,
  X,
  Search,
  RefreshCw,
  BookOpen,
  HelpCircle,
  FileText,
  Sparkles,
  ChevronDown,
  ChevronUp,
  Clock,
  Layers,
  Upload,
  Loader2,
  Info,
} from 'lucide-react';

function formatKeywordLabel(kw: string): string {
  return kw
    .trim()
    .split(/\s+/)
    .map((w) => {
      const lw = w.toLowerCase();
      if (['ai', 'ml', 'bkt', 'cpu', 'ram', 'tcp', 'ip', 'dns', 'sql', 'api', 'tls'].includes(lw)) {
        return lw.toUpperCase();
      }
      return w.charAt(0).toUpperCase() + w.slice(1);
    })
    .join(' ');
}

export const TopicsPage: React.FC = () => {
  const { activeCourse, refreshCourses } = useCourses();
  const courseReqSeqRef = useRef(0);
  const topicDetailSeqRef = useRef(0);

  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedTopic, setSelectedTopic] = useState<TopicItem | null>(null);
  const [relatedContent, setRelatedContent] = useState<TopicRelatedContent | null>(null);
  const [loadingTopics, setLoadingTopics] = useState(false);
  const [loadingRelated, setLoadingRelated] = useState(false);

  const [filterText, setFilterText] = useState('');
  const [selectedDocFilter, setSelectedDocFilter] = useState<string>('all');
  const [showAllPassages, setShowAllPassages] = useState(false);
  const [editingTopicId, setEditingTopicId] = useState<string | null>(null);
  const [editLabel, setEditLabel] = useState('');

  // Reclustering controls
  const [clusterChoice, setClusterChoice] = useState<string>('auto');
  const [reclustering, setReclustering] = useState(false);
  const [clusterNotice, setClusterNotice] = useState<string | null>(null);

  // Reader drawer
  const [readerDocId, setReaderDocId] = useState<string | null>(null);
  const [readerPage, setReaderPage] = useState<number | undefined>(undefined);
  const [readerSnippet, setReaderSnippet] = useState<string | undefined>(undefined);

  const loadTopicDetail = useCallback(async (topic: TopicItem) => {
    const seq = ++topicDetailSeqRef.current;
    setSelectedTopic(topic);
    setSelectedDocFilter('all');
    setShowAllPassages(false);
    setRelatedContent(null);
    setLoadingRelated(true);
    try {
      const res = await api.get<TopicRelatedContent>(`/topics/${topic.id}/related-content`);
      if (seq === topicDetailSeqRef.current) {
        setRelatedContent(res.data);
      }
    } catch (e) {
      console.error(e);
      if (seq === topicDetailSeqRef.current) {
        setRelatedContent(null);
      }
    } finally {
      if (seq === topicDetailSeqRef.current) {
        setLoadingRelated(false);
      }
    }
  }, []);

  const loadTopics = useCallback(
    async (courseId: string, preserveSelectedId?: string) => {
      const seq = ++courseReqSeqRef.current;
      // Clear stale data from previous course immediately so user never sees old course topics while switching
      setTopics([]);
      setDocs([]);
      setSelectedTopic(null);
      setRelatedContent(null);
      setLoadingTopics(true);
      setClusterNotice(null);
      try {
        const [topRes, docRes] = await Promise.all([
          api.get<TopicItem[]>(`/courses/${courseId}/topics`),
          api.get<DocumentItem[]>(`/courses/${courseId}/documents`),
        ]);
        if (seq !== courseReqSeqRef.current) return;

        setTopics(topRes.data);
        setDocs(docRes.data);
        if (topRes.data.length > 0) {
          const target =
            (preserveSelectedId && topRes.data.find((t) => t.id === preserveSelectedId)) ||
            topRes.data[0];
          await loadTopicDetail(target);
        }
      } catch (e) {
        console.error(e);
      } finally {
        if (seq === courseReqSeqRef.current) {
          setLoadingTopics(false);
        }
      }
    },
    [loadTopicDetail]
  );

  useEffect(() => {
    if (activeCourse?.id) {
      loadTopics(activeCourse.id);
    } else {
      courseReqSeqRef.current++;
      setTopics([]);
      setDocs([]);
      setSelectedTopic(null);
      setRelatedContent(null);
      setLoadingTopics(false);
    }
  }, [activeCourse?.id, loadTopics]);

  const hasBusyDocs = docs.some(
    (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
  );

  useEffect(() => {
    if (!activeCourse?.id || !hasBusyDocs) return;
    const timer = setInterval(async () => {
      try {
        const docRes = await api.get<DocumentItem[]>(`/courses/${activeCourse.id}/documents`);
        setDocs(docRes.data);
        const stillBusy = docRes.data.some(
          (d) => d.processing_status === 'pending' || d.processing_status === 'processing'
        );
        if (!stillBusy) {
          await refreshCourses(activeCourse.id);
          await loadTopics(activeCourse.id);
        }
      } catch (e) {
        console.error(e);
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [activeCourse?.id, hasBusyDocs, refreshCourses, loadTopics]);

  const handleSaveLabel = async (topicId: string) => {
    if (!editLabel.trim()) return;
    try {
      const res = await api.patch<TopicItem>(`/topics/${topicId}`, { label: editLabel.trim() });
      const updated = topics.map((t) => (t.id === topicId ? res.data : t));
      setTopics(updated);
      if (selectedTopic?.id === topicId) {
        setSelectedTopic(res.data);
        if (relatedContent) setRelatedContent({ ...relatedContent, label: res.data.label });
      }
      setEditingTopicId(null);
    } catch (e) {
      console.error(e);
    }
  };

  const handleRecluster = async () => {
    if (!activeCourse) return;
    setReclustering(true);
    setClusterNotice(null);
    try {
      const payload = clusterChoice === 'auto' ? {} : { n_clusters: parseInt(clusterChoice, 10) };
      const res = await api.post<ReclusterResult>(`/courses/${activeCourse.id}/topics/recluster`, payload);
      setTopics(res.data.topics);
      if (res.data.topics.length > 0) {
        await loadTopicDetail(res.data.topics[0]);
      }
      setClusterNotice(
        `Extracted ${res.data.n_clusters} concept clusters (Silhouette cohesion score: ${res.data.silhouette_score.toFixed(3)}) and regenerated the MCQ bank.`
      );
      await refreshCourses(activeCourse.id);
    } catch (err) {
      setClusterNotice(getApiErrorMessage(err, 'Could not re-extract topics.'));
    } finally {
      setReclustering(false);
    }
  };

  const openPassageInReader = (
    docId?: string,
    docFilename?: string,
    page?: number,
    snippet?: string
  ) => {
    const match =
      (docId && docs.find((d) => d.id === docId)) ||
      (docFilename && docs.find((d) => d.original_filename === docFilename)) ||
      docs[0];
    if (!match) return;
    setReaderDocId(match.id);
    setReaderPage(page);
    setReaderSnippet(snippet);
  };

  const filteredTopics = topics.filter((t) => {
    if (!filterText.trim()) return true;
    const q = filterText.toLowerCase();
    return (
      t.label.toLowerCase().includes(q) ||
      (t.keywords || '').toLowerCase().includes(q) ||
      (t.summary || '').toLowerCase().includes(q)
    );
  });

  const completedDocsCount = docs.filter((d) => d.processing_status === 'completed').length;
  const totalPassages = topics.reduce((sum, t) => sum + (t.chunk_count || 0), 0);
  const totalQuestions = topics.reduce((sum, t) => sum + (t.question_count || 0), 0);

  const visiblePassages = (relatedContent?.representative_chunks || []).filter((chunk) => {
    if (selectedDocFilter === 'all') return true;
    return chunk.document_id === selectedDocFilter;
  });

  const displayedPassages = showAllPassages ? visiblePassages : visiblePassages.slice(0, 6);
  const activeKeywords =
    relatedContent?.keywords && relatedContent.keywords.length > 0
      ? relatedContent.keywords
      : (selectedTopic?.keywords || '')
          .split(',')
          .map((k) => k.trim())
          .filter(Boolean);

  const activeSummary = relatedContent?.summary || selectedTopic?.summary;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 pb-5 border-b border-hairline">
        <div>
          <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">
            Step 2 · Unsupervised Topic Discovery (K-Means++ &amp; c-TF-IDF)
          </p>
          <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
            {activeCourse ? `${activeCourse.name} — Extracted Topics` : 'Extracted Topics'}
          </h1>
          <p className="text-sm text-ink-muted mt-1 max-w-2xl">
            Passages from your course PDFs are partitioned via K-Means++ clustering into coherent concept themes.
            Select a topic on the left to inspect its definition, extracted takeaways, and verbatim source passages.
          </p>
        </div>

        {topics.length > 0 && !loadingTopics && (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <label htmlFor="cluster-count" className="text-xs text-ink-subtle font-medium">
              Clusters (K):
            </label>
            <select
              id="cluster-count"
              value={clusterChoice}
              onChange={(e) => setClusterChoice(e.target.value)}
              className="px-2.5 py-1.5 text-xs bg-surface border border-hairline rounded-md text-ink focus:outline-none focus:border-cobalt-600"
            >
              <option value="auto">Auto (Silhouette)</option>
              <option value="3">3 topics</option>
              <option value="4">4 topics</option>
              <option value="5">5 topics</option>
              <option value="6">6 topics</option>
              <option value="8">8 topics</option>
              <option value="10">10 topics</option>
              <option value="12">12 topics</option>
            </select>
            <button
              type="button"
              onClick={handleRecluster}
              disabled={reclustering}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-hairline bg-surface hover:bg-rail text-ink rounded-md transition disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${reclustering ? 'animate-spin' : ''}`} />
              {reclustering ? 'Re-clustering...' : 'Re-cluster'}
            </button>
            <Link
              to="/quiz"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold bg-cobalt-700 hover:bg-cobalt-800 text-white rounded-md transition"
            >
              <HelpCircle className="w-3.5 h-3.5" />
              Take Full Quiz
            </Link>
          </div>
        )}
      </div>

      {/* Live Document Processing Banner */}
      {hasBusyDocs && (
        <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
            <Clock className="w-4 h-4 animate-spin text-amber-700" />
            <span>Indexing uploaded documents and updating topic clusters...</span>
          </div>
          <div className="space-y-2">
            {docs
              .filter((d) => d.processing_status === 'pending' || d.processing_status === 'processing')
              .map((d) => (
                <div key={d.id} className="space-y-1">
                  <div className="flex items-center justify-between text-xs text-amber-900">
                    <span className="font-medium truncate">{d.original_filename}</span>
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
        </div>
      )}

      {/* Quick Stats Strip */}
      {topics.length > 0 && !loadingTopics && (
        <div className="bg-surface border border-hairline rounded-lg grid grid-cols-2 sm:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-hairline">
          <div className="px-4 py-3">
            <div className="text-[11px] uppercase tracking-wider text-ink-subtle">Extracted Topics</div>
            <div className="text-xl font-semibold font-mono text-ink mt-0.5 tabular-nums">
              {topics.length}
            </div>
          </div>
          <div className="px-4 py-3">
            <div className="text-[11px] uppercase tracking-wider text-ink-subtle">Source Documents</div>
            <div className="text-xl font-semibold font-mono text-ink mt-0.5 tabular-nums">
              {completedDocsCount}
            </div>
          </div>
          <div className="px-4 py-3">
            <div className="text-[11px] uppercase tracking-wider text-ink-subtle">Indexed Passages</div>
            <div className="text-xl font-semibold font-mono text-ink mt-0.5 tabular-nums">
              {totalPassages}
            </div>
          </div>
          <div className="px-4 py-3">
            <div className="text-[11px] uppercase tracking-wider text-ink-subtle">Quiz Questions</div>
            <div className="text-xl font-semibold font-mono text-cobalt-700 mt-0.5 tabular-nums">
              {totalQuestions}
            </div>
          </div>
        </div>
      )}

      {clusterNotice && (
        <div className="px-4 py-2.5 bg-cobalt-50 border border-cobalt-100 rounded-md text-xs text-cobalt-800">
          {clusterNotice}
        </div>
      )}

      {/* Main Content */}
      {!activeCourse ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-3">
          <p className="text-sm font-medium text-ink">Select or create a course first</p>
          <Link
            to="/courses"
            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-cobalt-700 text-white rounded-md hover:bg-cobalt-800"
          >
            Go to Courses &amp; PDFs
          </Link>
        </div>
      ) : loadingTopics ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-2.5">
          <Loader2 className="w-6 h-6 animate-spin text-cobalt-700 mx-auto" />
          <p className="text-sm font-semibold text-ink">
            Loading extracted topics for "{activeCourse.name}"...
          </p>
          <p className="text-xs text-ink-subtle max-w-md mx-auto">
            Fetching discovered concept clusters, contrastive TF-IDF labels, and indexed passages from the database.
          </p>
        </div>
      ) : topics.length === 0 && !hasBusyDocs ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-3">
          <Layers className="w-8 h-8 text-ink-subtle mx-auto" />
          <p className="text-sm font-medium text-ink">No topics extracted yet for {activeCourse.name}</p>
          <p className="text-xs text-ink-subtle max-w-md mx-auto">
            Upload one or more PDF files in Courses &amp; PDFs — StudyPal will run K-Means++ clustering,
            organize all passages under each topic, and prepare your quiz.
          </p>
          <Link
            to="/courses"
            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-cobalt-700 text-white rounded-md hover:bg-cobalt-800"
          >
            <Upload className="w-3.5 h-3.5" />
            Upload PDFs
          </Link>
        </div>
      ) : topics.length > 0 ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left Column: Clean Topic Directory */}
          <aside className="lg:col-span-4 space-y-3 lg:sticky lg:top-20">
            <div className="relative">
              <Search className="w-4 h-4 absolute left-3 top-2.5 text-ink-subtle" />
              <input
                type="text"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                placeholder="Filter topics or keywords..."
                className="w-full pl-9 pr-3 py-2 bg-surface border border-hairline rounded-md text-sm text-ink placeholder-ink-subtle focus:outline-none focus:border-cobalt-600"
              />
            </div>

            <div className="bg-surface border border-hairline rounded-lg divide-y divide-hairline overflow-hidden max-h-[75vh] overflow-y-auto">
              {filteredTopics.length === 0 ? (
                <div className="p-6 text-center text-xs text-ink-subtle">
                  No topics match "{filterText}".
                </div>
              ) : (
                filteredTopics.map((topic) => {
                  const isSelected = selectedTopic?.id === topic.id;
                  const isEditing = editingTopicId === topic.id;
                  const topicNum = String(topic.cluster_index + 1).padStart(2, '0');
                  const kws = (topic.keywords || '')
                    .split(',')
                    .map((k) => k.trim())
                    .filter(Boolean);

                  return (
                    <div
                      key={topic.id}
                      onClick={() => {
                        if (!isEditing) loadTopicDetail(topic);
                      }}
                      className={`p-4 cursor-pointer transition border-l-[3px] ${
                        isSelected
                          ? 'bg-cobalt-50/75 border-l-cobalt-700'
                          : 'border-l-transparent hover:bg-paper/80'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 text-[11px] font-mono text-ink-subtle mb-1.5">
                        <span className={isSelected ? 'text-cobalt-700 font-semibold' : ''}>
                          TOPIC {topicNum}
                          {topic.page_start && topic.page_end
                            ? topic.page_start === topic.page_end
                              ? ` · p. ${topic.page_start}`
                              : ` · pp. ${topic.page_start}–${topic.page_end}`
                            : ''}
                        </span>
                        <span>
                          {topic.chunk_count} {topic.chunk_count === 1 ? 'passage' : 'passages'}
                        </span>
                      </div>

                      {isEditing ? (
                        <div className="flex items-center gap-1.5 my-1" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="text"
                            value={editLabel}
                            onChange={(e) => setEditLabel(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') handleSaveLabel(topic.id);
                              if (e.key === 'Escape') setEditingTopicId(null);
                            }}
                            autoFocus
                            className="flex-1 px-2 py-1 text-sm bg-surface border border-cobalt-600 rounded focus:outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => handleSaveLabel(topic.id)}
                            className="p-1 text-emerald-700 hover:bg-emerald-50 rounded"
                            title="Save label"
                          >
                            <Check className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingTopicId(null)}
                            className="p-1 text-ink-subtle hover:bg-rail rounded"
                            title="Cancel"
                          >
                            <X className="w-4 h-4" />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="text-[14.5px] font-semibold text-ink leading-snug">
                            {topic.label}
                          </h3>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setEditingTopicId(topic.id);
                              setEditLabel(topic.label);
                            }}
                            className="p-1 text-ink-subtle hover:text-ink rounded shrink-0"
                            title="Rename topic"
                          >
                            <Edit2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      )}

                      {topic.summary && (
                        <p className="text-xs text-ink-muted mt-1.5 line-clamp-2 leading-relaxed">
                          {topic.summary}
                        </p>
                      )}

                      <div className="flex items-center justify-between gap-2 mt-2.5">
                        <div className="flex flex-wrap gap-1 min-w-0">
                          {kws.slice(0, 3).map((kw, i) => (
                            <span
                              key={i}
                              className="px-1.5 py-0.5 bg-paper border border-hairline text-[10.5px] text-ink-muted rounded"
                            >
                              {formatKeywordLabel(kw)}
                            </span>
                          ))}
                        </div>
                        <span className="text-[11px] font-mono text-cobalt-700 shrink-0">
                          {topic.question_count ?? 0} Qs
                        </span>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </aside>

          {/* Right Column: Clearly Defined Topic + Structured Content Under It */}
          <section className="lg:col-span-8 space-y-5">
            {selectedTopic ? (
              <>
                {/* 1. Topic Definition Card */}
                <div className="bg-surface border border-hairline rounded-lg p-6 space-y-5">
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                    <div className="space-y-1.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-xs font-mono text-ink-subtle">
                        <span className="px-2 py-0.5 bg-cobalt-50 text-cobalt-700 border border-cobalt-100 rounded font-semibold">
                          Topic {String(selectedTopic.cluster_index + 1).padStart(2, '0')} of{' '}
                          {String(topics.length).padStart(2, '0')}
                        </span>
                        <span>·</span>
                        <span>
                          {selectedTopic.chunk_count}{' '}
                          {selectedTopic.chunk_count === 1 ? 'passage' : 'passages'}
                        </span>
                        {selectedTopic.page_start && selectedTopic.page_end && (
                          <>
                            <span>·</span>
                            <span>
                              {selectedTopic.page_start === selectedTopic.page_end
                                ? `Page ${selectedTopic.page_start}`
                                : `Pages ${selectedTopic.page_start}–${selectedTopic.page_end}`}
                            </span>
                          </>
                        )}
                        <span>·</span>
                        <span>{selectedTopic.question_count ?? 0} quiz questions</span>
                      </div>

                      <h2 className="font-serif text-2xl sm:text-[26px] font-medium text-ink leading-tight pt-1">
                        {selectedTopic.label}
                      </h2>
                    </div>

                    <Link
                      to={`/quiz?topicId=${selectedTopic.id}`}
                      className="inline-flex items-center gap-1.5 px-4 py-2.5 bg-cobalt-700 hover:bg-cobalt-800 text-white text-xs font-semibold rounded-md transition shrink-0"
                    >
                      <HelpCircle className="w-4 h-4" />
                      Quiz This Topic
                    </Link>
                  </div>

                  {/* Topic Definition Callout */}
                  {activeSummary && (
                    <div className="p-4 rounded-md bg-paper border-l-[3px] border-l-cobalt-700 border border-hairline space-y-1">
                      <div className="text-[11px] font-mono uppercase tracking-wider text-cobalt-700 font-semibold">
                        Topic Definition (Centroid Extractive Summary)
                      </div>
                      <p className="text-[14.5px] text-ink leading-relaxed">{activeSummary}</p>
                    </div>
                  )}

                  {/* Key Concepts & Contributing PDFs */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
                    {activeKeywords.length > 0 && (
                      <div className="space-y-2">
                        <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                          Core Concepts (c-TF-IDF Keyphrases)
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {activeKeywords.map((kw, idx) => (
                            <span
                              key={idx}
                              className="px-2.5 py-1 rounded-md bg-paper border border-hairline text-xs font-medium text-ink"
                            >
                              {formatKeywordLabel(kw)}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {relatedContent?.document_breakdown && relatedContent.document_breakdown.length > 0 && (
                      <div className="space-y-2">
                        <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                          Source Material Coverage
                        </div>
                        <div className="space-y-1.5">
                          {relatedContent.document_breakdown.map((docInfo) => (
                            <div
                              key={docInfo.document_id}
                              className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-md bg-paper border border-hairline text-xs"
                            >
                              <span className="inline-flex items-center gap-1.5 font-medium text-ink truncate">
                                <FileText className="w-3.5 h-3.5 text-cobalt-700 shrink-0" />
                                <span className="truncate">{docInfo.document_title}</span>
                              </span>
                              <span className="font-mono text-[11px] text-ink-subtle shrink-0">
                                {docInfo.chunk_count}p
                                {docInfo.page_start && docInfo.page_end
                                  ? docInfo.page_start === docInfo.page_end
                                    ? ` · p.${docInfo.page_start}`
                                    : ` · pp.${docInfo.page_start}–${docInfo.page_end}`
                                  : ''}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                {/* 2. Key Takeaways Extracted Under This Topic */}
                {loadingRelated ? (
                  <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-2">
                    <Loader2 className="w-5 h-5 animate-spin text-cobalt-700 mx-auto" />
                    <p className="text-sm text-ink-muted">
                      Loading takeaways and source passages for "{selectedTopic.label}"...
                    </p>
                  </div>
                ) : relatedContent ? (
                  <>
                    {relatedContent.key_points && relatedContent.key_points.length > 0 && (
                      <div className="bg-surface border border-hairline rounded-lg p-6 space-y-4">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <Sparkles className="w-4 h-4 text-cobalt-700" />
                            <h3 className="text-sm font-semibold text-ink">
                              Key Takeaways Under This Topic
                            </h3>
                          </div>
                          <span className="text-[11px] font-mono text-ink-subtle">
                            Extracted directly from source text
                          </span>
                        </div>

                        <ul className="space-y-2.5">
                          {relatedContent.key_points.map((pt, idx) => (
                            <li
                              key={idx}
                              className="p-3.5 rounded-md bg-paper/80 border border-hairline flex flex-col sm:flex-row sm:items-start justify-between gap-3"
                            >
                              <div className="flex items-start gap-2.5 min-w-0">
                                <span className="w-5 h-5 rounded-full bg-cobalt-50 border border-cobalt-100 text-cobalt-700 font-mono text-[11px] font-semibold flex items-center justify-center shrink-0 mt-0.5">
                                  {idx + 1}
                                </span>
                                <p className="text-sm text-ink leading-relaxed">{pt.text}</p>
                              </div>
                              <button
                                type="button"
                                onClick={() =>
                                  openPassageInReader(
                                    pt.document_id,
                                    pt.document_title,
                                    pt.page_number,
                                    pt.text
                                  )
                                }
                                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-surface border border-hairline text-[11px] font-mono text-cobalt-700 hover:bg-cobalt-50 shrink-0 self-start transition"
                                title="Open exact citation in reader"
                              >
                                <BookOpen className="w-3 h-3" />
                                <span className="max-w-[130px] truncate">{pt.document_title}</span>
                                {pt.page_number ? ` · p.${pt.page_number}` : ''}
                              </button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {/* 3. Full Content & Passages Under This Topic */}
                    <div className="bg-surface border border-hairline rounded-lg p-6 space-y-4">
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-hairline">
                        <div>
                          <h3 className="text-sm font-semibold text-ink">
                            Content &amp; Source Passages ({visiblePassages.length}
                            {relatedContent.total_chunks &&
                            relatedContent.total_chunks > visiblePassages.length &&
                            selectedDocFilter === 'all'
                              ? ` shown of ${relatedContent.total_chunks}`
                              : ''}
                            )
                          </h3>
                          <p className="text-xs text-ink-subtle mt-0.5">
                            Verbatim excerpts from your uploaded documents assigned to this topic cluster
                          </p>
                        </div>

                        {relatedContent.document_breakdown &&
                          relatedContent.document_breakdown.length > 1 && (
                            <div className="flex flex-wrap items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => setSelectedDocFilter('all')}
                                className={`px-2.5 py-1 rounded-md text-xs font-medium border transition ${
                                  selectedDocFilter === 'all'
                                    ? 'bg-cobalt-700 text-white border-cobalt-700'
                                    : 'bg-paper text-ink-muted border-hairline hover:text-ink'
                                }`}
                              >
                                All PDFs
                              </button>
                              {relatedContent.document_breakdown.map((docInfo) => (
                                <button
                                  key={docInfo.document_id}
                                  type="button"
                                  onClick={() => setSelectedDocFilter(docInfo.document_id)}
                                  className={`px-2.5 py-1 rounded-md text-xs font-medium border transition max-w-[180px] truncate ${
                                    selectedDocFilter === docInfo.document_id
                                      ? 'bg-cobalt-700 text-white border-cobalt-700'
                                      : 'bg-paper text-ink-muted border-hairline hover:text-ink'
                                  }`}
                                  title={docInfo.document_title}
                                >
                                  {docInfo.document_title}
                                </button>
                              ))}
                            </div>
                          )}
                      </div>

                      {displayedPassages.length === 0 ? (
                        <div className="py-8 text-center text-xs text-ink-subtle">
                          No passages found for the selected filter.
                        </div>
                      ) : (
                        <div className="space-y-3.5">
                          {displayedPassages.map((chunk) => (
                            <article
                              key={chunk.id}
                              className="p-4 sm:p-5 bg-paper/70 border border-hairline rounded-lg space-y-2.5"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-ink-subtle">
                                <div className="flex flex-wrap items-center gap-2">
                                  {chunk.document_title && (
                                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-surface border border-hairline text-ink font-sans font-medium">
                                      <FileText className="w-3 h-3 text-cobalt-700" />
                                      {chunk.document_title}
                                    </span>
                                  )}
                                  <span className="px-2 py-0.5 rounded bg-surface border border-hairline">
                                    {chunk.page_number
                                      ? `Page ${chunk.page_number}`
                                      : `Passage #${chunk.chunk_index + 1}`}
                                  </span>
                                  <span>{chunk.word_count} words</span>
                                </div>

                                <button
                                  type="button"
                                  onClick={() =>
                                    openPassageInReader(
                                      chunk.document_id,
                                      chunk.document_title,
                                      chunk.page_number,
                                      chunk.text_content
                                    )
                                  }
                                  className="inline-flex items-center gap-1 text-cobalt-700 hover:underline font-sans font-semibold"
                                >
                                  <BookOpen className="w-3.5 h-3.5" />
                                  Open in reader
                                </button>
                              </div>

                              <p className="font-serif text-[15.5px] leading-[1.75] text-ink whitespace-pre-line">
                                {chunk.text_content}
                              </p>
                            </article>
                          ))}
                        </div>
                      )}

                      {visiblePassages.length > 6 && (
                        <div className="pt-2 flex justify-center">
                          <button
                            type="button"
                            onClick={() => setShowAllPassages(!showAllPassages)}
                            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold border border-hairline bg-paper hover:bg-rail text-ink rounded-md transition"
                          >
                            {showAllPassages ? (
                              <>
                                <ChevronUp className="w-3.5 h-3.5" />
                                Show fewer passages
                              </>
                            ) : (
                              <>
                                <ChevronDown className="w-3.5 h-3.5" />
                                Show all {visiblePassages.length} passages under this topic
                              </>
                            )}
                          </button>
                        </div>
                      )}
                    </div>
                  </>
                ) : null}

                {/* Academic Clustering Note */}
                <div className="p-3.5 rounded-md bg-paper border border-hairline text-xs text-ink-muted flex items-start gap-2.5">
                  <Info className="w-4 h-4 text-cobalt-700 shrink-0 mt-0.5" />
                  <div>
                    <strong className="text-ink">Topic Discovery Method:</strong> Chunks are clustered with{' '}
                    <span className="font-mono">K-Means++</span> initialization, choosing cluster count{' '}
                    <span className="font-mono">K</span> via Silhouette cohesion evaluation. Distinct labels are
                    derived using contrastive cluster-pooled <span className="font-mono">c-TF-IDF</span> so
                    shared boilerplate terms do not mask topic-specific concepts.
                  </div>
                </div>
              </>
            ) : null}
          </section>
        </div>
      ) : null}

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
