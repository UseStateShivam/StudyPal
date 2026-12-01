import React, { useEffect, useState, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { api, getApiErrorMessage } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import { TopicItem, TopicRelatedContent, ReclusterResult, DocumentItem } from '../../types';
import { BookReaderDrawer } from '../../components/BookReaderDrawer';
import { Edit2, Check, X, Search, RefreshCw, BookOpen, HelpCircle } from 'lucide-react';

export const TopicsPage: React.FC = () => {
  const { activeCourse, refreshCourses } = useCourses();
  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedTopic, setSelectedTopic] = useState<TopicItem | null>(null);
  const [relatedContent, setRelatedContent] = useState<TopicRelatedContent | null>(null);
  const [loadingTopics, setLoadingTopics] = useState(false);
  const [loadingRelated, setLoadingRelated] = useState(false);

  const [filterText, setFilterText] = useState('');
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
    setSelectedTopic(topic);
    setLoadingRelated(true);
    try {
      const res = await api.get<TopicRelatedContent>(`/topics/${topic.id}/related-content`);
      setRelatedContent(res.data);
    } catch (e) {
      console.error(e);
    } finally {
      setLoadingRelated(false);
    }
  }, []);

  const loadTopics = useCallback(async (courseId: string) => {
    setLoadingTopics(true);
    setClusterNotice(null);
    try {
      const [topRes, docRes] = await Promise.all([
        api.get<TopicItem[]>(`/courses/${courseId}/topics`),
        api.get<DocumentItem[]>(`/courses/${courseId}/documents`),
      ]);
      setTopics(topRes.data);
      setDocs(docRes.data);
      if (topRes.data.length > 0) {
        loadTopicDetail(topRes.data[0]);
      } else {
        setSelectedTopic(null);
        setRelatedContent(null);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoadingTopics(false);
    }
  }, [loadTopicDetail]);

  useEffect(() => {
    if (activeCourse?.id) {
      loadTopics(activeCourse.id);
    }
  }, [activeCourse?.id, loadTopics]);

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
        loadTopicDetail(res.data.topics[0]);
      }
      setClusterNotice(
        `Grouped into ${res.data.n_clusters} topics (Silhouette score: ${res.data.silhouette_score.toFixed(3)}) and refreshed quiz bank.`
      );
      await refreshCourses(activeCourse.id);
    } catch (err) {
      setClusterNotice(getApiErrorMessage(err, 'Could not re-cluster topics.'));
    } finally {
      setReclustering(false);
    }
  };

  const openSnippetInReader = (docFilename: string, page?: number, snippet?: string) => {
    const match = docs.find((d) => d.original_filename === docFilename) || docs[0];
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
      (t.keywords || '').toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-5 border-b border-hairline">
        <div>
          <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">Concept Map</p>
          <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
            Discovered Book Topics
          </h1>
          <p className="text-sm text-ink-muted mt-1">
            Unsupervised K-Means++ clustering groups passages from your books into distinct topics. Rename any label or inspect source pages.
          </p>
        </div>

        {topics.length > 0 && (
          <div className="flex items-center gap-2 shrink-0">
            <label htmlFor="cluster-count" className="text-xs text-ink-subtle">
              Topics:
            </label>
            <select
              id="cluster-count"
              value={clusterChoice}
              onChange={(e) => setClusterChoice(e.target.value)}
              className="px-2.5 py-1.5 text-xs bg-surface border border-hairline rounded-md text-ink focus:outline-none focus:border-cobalt-600"
            >
              <option value="auto">Auto (Silhouette)</option>
              <option value="4">4 topics</option>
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
              {reclustering ? 'Grouping...' : 'Re-group'}
            </button>
          </div>
        )}
      </div>

      {clusterNotice && (
        <div className="px-4 py-2.5 bg-cobalt-50 border border-cobalt-100 rounded-md text-xs text-cobalt-800">
          {clusterNotice}
        </div>
      )}

      {loadingTopics ? (
        <div className="py-16 text-center text-sm text-ink-subtle">Loading topics...</div>
      ) : topics.length === 0 ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-3">
          <p className="text-sm font-medium text-ink">No topics discovered yet for this course</p>
          <p className="text-xs text-ink-subtle">
            Upload a PDF book or lecture notes in the Library to automatically cluster its concepts.
          </p>
          <Link
            to="/courses"
            className="inline-flex items-center px-3.5 py-2 text-xs font-semibold bg-cobalt-700 text-white rounded-md hover:bg-cobalt-800"
          >
            Go to Library
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left: Topic Index */}
          <div className="lg:col-span-5 space-y-3">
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

            <div className="bg-surface border border-hairline rounded-lg divide-y divide-hairline overflow-hidden">
              {filteredTopics.map((topic) => {
                const isSelected = selectedTopic?.id === topic.id;
                const isEditing = editingTopicId === topic.id;
                return (
                  <div
                    key={topic.id}
                    onClick={() => {
                      if (!isEditing) loadTopicDetail(topic);
                    }}
                    className={`p-4 cursor-pointer transition ${
                      isSelected ? 'bg-cobalt-50/70 border-l-2 border-l-cobalt-700' : 'hover:bg-paper'
                    }`}
                  >
                    <div className="flex items-center justify-between text-[11px] font-mono text-ink-subtle mb-1">
                      <span>
                        Cluster {topic.cluster_index + 1}
                        {topic.page_start && topic.page_end
                          ? ` · pp. ${topic.page_start}–${topic.page_end}`
                          : ''}
                      </span>
                      <span>{topic.chunk_count} passages</span>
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
                        >
                          <Check className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingTopicId(null)}
                          className="p-1 text-ink-subtle hover:bg-rail rounded"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>
                    ) : (
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold text-ink truncate">{topic.label}</h3>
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

                    {topic.keywords && (
                      <div className="flex flex-wrap gap-1 mt-2">
                        {topic.keywords.split(',').slice(0, 5).map((kw, i) => (
                          <span
                            key={i}
                            className="px-1.5 py-0.5 bg-paper border border-hairline text-[11px] text-ink-muted rounded"
                          >
                            {kw.trim()}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right: Topic Study Inspector */}
          <div className="lg:col-span-7 bg-surface border border-hairline rounded-lg p-6">
            {selectedTopic ? (
              <div className="space-y-5">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 pb-4 border-b border-hairline">
                  <div>
                    <div className="flex items-center gap-2 text-xs font-mono text-ink-subtle">
                      <span>{selectedTopic.is_custom_label ? 'Custom label' : 'Auto-labeled cluster'}</span>
                      <span>·</span>
                      <span>{selectedTopic.question_count ?? 0} quiz questions</span>
                    </div>
                    <h2 className="font-serif text-2xl font-medium text-ink mt-1">
                      {selectedTopic.label}
                    </h2>
                    {selectedTopic.summary && (
                      <p className="text-sm text-ink-muted mt-2 leading-relaxed">
                        {selectedTopic.summary}
                      </p>
                    )}
                  </div>

                  <Link
                    to={`/quiz?topicId=${selectedTopic.id}`}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-cobalt-700 hover:bg-cobalt-800 text-white text-xs font-semibold rounded-md transition shrink-0"
                  >
                    <HelpCircle className="w-3.5 h-3.5" />
                    Quiz This Topic
                  </Link>
                </div>

                {loadingRelated ? (
                  <div className="py-12 text-center text-sm text-ink-subtle">
                    Loading representative book passages...
                  </div>
                ) : relatedContent ? (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between text-xs text-ink-subtle">
                      <span>
                        Representative passages ({relatedContent.representative_chunks.length} shown of {selectedTopic.chunk_count})
                      </span>
                      {relatedContent.contributing_documents.length > 0 && (
                        <span className="truncate max-w-xs">
                          From: {relatedContent.contributing_documents.join(', ')}
                        </span>
                      )}
                    </div>

                    <div className="space-y-3">
                      {relatedContent.representative_chunks.map((chunk) => (
                        <div
                          key={chunk.id}
                          className="p-4 bg-paper border border-hairline rounded-md space-y-2"
                        >
                          <div className="flex items-center justify-between text-[11px] font-mono text-ink-subtle">
                            <span>
                              {chunk.page_number ? `Page ${chunk.page_number}` : `Passage #${chunk.chunk_index + 1}`} · {chunk.word_count} words
                            </span>
                            {relatedContent.contributing_documents[0] && (
                              <button
                                type="button"
                                onClick={() =>
                                  openSnippetInReader(
                                    relatedContent.contributing_documents[0],
                                    chunk.page_number,
                                    chunk.text_content
                                  )
                                }
                                className="inline-flex items-center gap-1 text-cobalt-700 hover:underline font-sans font-medium"
                              >
                                <BookOpen className="w-3 h-3" /> Open in reader
                              </button>
                            )}
                          </div>
                          <p className="font-serif text-[15px] leading-relaxed text-ink">
                            {chunk.text_content}
                          </p>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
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
