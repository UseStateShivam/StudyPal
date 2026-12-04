import React, { useState, useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { api, getApiErrorMessage } from '../../lib/api';
import { useCourses } from '../../context/CourseContext';
import { DocumentItem, TopicItem, SearchResponse } from '../../types';
import { BookReaderDrawer } from '../../components/BookReaderDrawer';
import { Search, BookOpen, SlidersHorizontal, Loader2, Info } from 'lucide-react';

function highlightMatches(text: string, query: string): React.ReactNode {
  const terms = Array.from(
    new Set(
      query
        .trim()
        .split(/\s+/)
        .map((t) => t.replace(/[^\w-]/g, ''))
        .filter((t) => t.length >= 3)
    )
  );
  if (terms.length === 0) return text;
  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const splitRegex = new RegExp(`(${escaped.join('|')})`, 'gi');
  const matchRegex = new RegExp(`^(${escaped.join('|')})$`, 'i');
  const parts = text.split(splitRegex);
  return parts.map((part, idx) =>
    matchRegex.test(part) ? (
      <mark key={idx} className="bg-amber-100 text-ink px-0.5 rounded">
        {part}
      </mark>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    )
  );
}

interface SearchConfigResp {
  default_retrieval_method: 'hybrid' | 'tfidf' | 'embedding';
  supported_methods: string[];
  dense_available?: boolean;
  embedding_model?: string;
}

export const SearchPage: React.FC = () => {
  const { activeCourse } = useCourses();
  const loadSeqRef = useRef(0);

  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [loadingCourseIndex, setLoadingCourseIndex] = useState(false);
  const [denseAvailable, setDenseAvailable] = useState<boolean>(true);

  const [query, setQuery] = useState('');
  const [method, setMethod] = useState<'hybrid' | 'tfidf' | 'embedding'>('hybrid');
  const [topK, setTopK] = useState<number>(5);
  const [filterDocId, setFilterDocId] = useState<string>('');
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Reader Drawer
  const [readerDocId, setReaderDocId] = useState<string | null>(null);
  const [readerPage, setReaderPage] = useState<number | undefined>(undefined);
  const [readerSnippet, setReaderSnippet] = useState<string | undefined>(undefined);

  useEffect(() => {
    const seq = ++loadSeqRef.current;
    // Immediately reset previous course state so switching courses never leaves stale index data
    setDocs([]);
    setTopics([]);
    setResults(null);
    setQuery('');
    setFilterDocId('');
    setError(null);

    if (!activeCourse?.id) {
      setLoadingCourseIndex(false);
      return;
    }

    setLoadingCourseIndex(true);
    Promise.all([
      api.get<DocumentItem[]>(`/courses/${activeCourse.id}/documents`),
      api.get<TopicItem[]>(`/courses/${activeCourse.id}/topics`),
      api.get<SearchConfigResp>(`/courses/${activeCourse.id}/search/config`),
    ])
      .then(([dRes, tRes, cfgRes]) => {
        if (seq !== loadSeqRef.current) return;
        setDocs(dRes.data.filter((d) => d.processing_status === 'completed'));
        setTopics(tRes.data);
        const hasDense = cfgRes.data.dense_available ?? true;
        setDenseAvailable(hasDense);
        if (!hasDense) {
          setMethod('tfidf');
        }
      })
      .catch(console.error)
      .finally(() => {
        if (seq === loadSeqRef.current) {
          setLoadingCourseIndex(false);
        }
      });
  }, [activeCourse?.id]);

  const executeSearch = async (searchQuery: string) => {
    if (!searchQuery.trim() || !activeCourse) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.post<SearchResponse>(`/courses/${activeCourse.id}/search`, {
        query: searchQuery.trim(),
        retrieval_method: method,
        top_k: topK,
        document_id: filterDocId || undefined,
      });
      setResults(res.data);
    } catch (err) {
      setError(getApiErrorMessage(err, 'Search failed. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    executeSearch(query);
  };

  const suggestedQueries = topics
    .slice(0, 4)
    .map((t) => {
      const kws = (t.keywords || '')
        .split(',')
        .map((k) => k.trim())
        .filter(Boolean);
      return kws.length >= 2 ? `${kws[0]} ${kws[1]}` : t.label;
    })
    .filter(Boolean);

  return (
    <div className="space-y-6">
      <div className="pb-5 border-b border-hairline">
        <p className="text-xs font-mono uppercase tracking-wider text-ink-subtle">
          Information Retrieval · Zero-Hallucination Passage Search
        </p>
        <h1 className="font-serif text-3xl font-medium text-ink tracking-tight mt-1">
          {activeCourse ? `${activeCourse.name} — Search Content` : 'Search Content'}
        </h1>
        <p className="text-sm text-ink-muted mt-1 max-w-2xl">
          Queries retrieve exact verbatim excerpts from uploaded PDFs ranked by cosine similarity with page-level
          citations—never synthesized or paraphrased by a generative model.
        </p>
      </div>

      {!activeCourse ? (
        <div className="bg-surface border border-hairline rounded-lg p-10 text-center text-sm text-ink-subtle">
          Create or select a course first.
        </div>
      ) : loadingCourseIndex ? (
        <div className="bg-surface border border-hairline rounded-lg p-12 text-center space-y-2.5">
          <Loader2 className="w-6 h-6 animate-spin text-cobalt-700 mx-auto" />
          <p className="text-sm font-semibold text-ink">
            Loading search index for "{activeCourse.name}"...
          </p>
          <p className="text-xs text-ink-subtle">
            Checking indexed documents, topic terms, and retrieval configuration.
          </p>
        </div>
      ) : docs.length === 0 ? (
        <div className="bg-surface border border-hairline rounded-lg p-10 text-center space-y-3">
          <p className="text-sm font-medium text-ink">No indexed documents available in {activeCourse.name}</p>
          <p className="text-xs text-ink-subtle">
            Upload a PDF or lecture notes in Courses &amp; PDFs to search across its passages.
          </p>
          <Link
            to="/courses"
            className="inline-flex items-center px-3.5 py-2 bg-cobalt-700 text-white text-xs font-semibold rounded-md hover:bg-cobalt-800"
          >
            Go to Courses &amp; PDFs
          </Link>
        </div>
      ) : (
        <>
          {/* Search Controls */}
          <div className="bg-surface border border-hairline rounded-lg p-5 space-y-4">
            <form onSubmit={handleSearch} className="space-y-4">
              <div className="flex flex-col sm:flex-row gap-2.5">
                <div className="relative flex-1">
                  <Search className="w-4 h-4 absolute left-3.5 top-3 text-ink-subtle" />
                  <input
                    type="text"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Enter concept keywords or a topic phrase from your course..."
                    className="w-full pl-10 pr-4 py-2.5 bg-paper border border-hairline rounded-md text-ink placeholder-ink-subtle text-sm focus:border-cobalt-600 focus:bg-surface focus:outline-none"
                  />
                </div>
                <button
                  type="submit"
                  disabled={loading || !query.trim()}
                  className="inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-cobalt-700 hover:bg-cobalt-800 text-white font-semibold text-sm rounded-md transition disabled:opacity-50 shrink-0"
                >
                  {loading && <Loader2 className="w-4 h-4 animate-spin" />}
                  {loading ? 'Retrieving...' : 'Search'}
                </button>
              </div>

              {suggestedQueries.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-ink-subtle">Suggested terms from this course:</span>
                  {suggestedQueries.map((sq, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => {
                        setQuery(sq);
                        executeSearch(sq);
                      }}
                      className="px-2.5 py-1 bg-paper hover:bg-rail border border-hairline rounded-md text-ink-muted hover:text-ink transition"
                    >
                      {sq}
                    </button>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-4 pt-3 border-t border-hairline text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-ink-subtle flex items-center gap-1 mr-1">
                    <SlidersHorizontal className="w-3.5 h-3.5" /> Retrieval Mode:
                  </span>
                  {(['hybrid', 'tfidf', 'embedding'] as const)
                    .filter((m) => denseAvailable || m === 'tfidf')
                    .map((m) => (
                      <button
                        type="button"
                        key={m}
                        onClick={() => setMethod(m)}
                        className={`px-2.5 py-1 rounded-md font-medium border transition ${
                          method === m
                            ? 'bg-cobalt-50 text-cobalt-700 border-cobalt-100'
                            : 'bg-paper text-ink-muted border-hairline hover:text-ink'
                        }`}
                      >
                        {m === 'hybrid'
                          ? 'Hybrid (TF-IDF + Semantic)'
                          : m === 'tfidf'
                          ? 'Lexical TF-IDF (Exact Terms)'
                          : 'Semantic (Sentence-BERT)'}
                      </button>
                    ))}
                  {!denseAvailable && (
                    <span className="text-[11px] font-mono text-ink-subtle">
                      (Serverless lexical mode active)
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-3">
                  {docs.length > 1 && (
                    <select
                      value={filterDocId}
                      onChange={(e) => setFilterDocId(e.target.value)}
                      className="px-2.5 py-1 bg-paper border border-hairline rounded-md text-ink text-xs focus:outline-none"
                    >
                      <option value="">All Documents ({docs.length})</option>
                      {docs.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.original_filename}
                        </option>
                      ))}
                    </select>
                  )}

                  <select
                    value={topK}
                    onChange={(e) => setTopK(Number(e.target.value))}
                    className="px-2.5 py-1 bg-paper border border-hairline rounded-md text-ink text-xs focus:outline-none"
                  >
                    <option value={5}>Top 5</option>
                    <option value={10}>Top 10</option>
                    <option value={15}>Top 15</option>
                  </select>
                </div>
              </div>
            </form>
          </div>

          {error && (
            <div className="p-3 bg-red-50 border border-red-200 rounded-md text-xs text-red-800">
              {error}
            </div>
          )}

          {/* Active Search Progress Indicator */}
          {loading && (
            <div className="bg-surface border border-hairline rounded-lg p-8 text-center space-y-2">
              <Loader2 className="w-5 h-5 animate-spin text-cobalt-700 mx-auto" />
              <p className="text-sm font-medium text-ink">
                Ranking passages across {docs.length} document{docs.length === 1 ? '' : 's'}...
              </p>
              <p className="text-xs text-ink-subtle">
                Computing {method === 'tfidf' ? 'TF-IDF n-gram cosine similarity' : 'hybrid similarity scores'} and
                diversifying top-{topK} excerpts by page.
              </p>
            </div>
          )}

          {/* Results */}
          {!loading && results && (
            <div className="space-y-4">
              <div className="flex items-center justify-between text-xs text-ink-subtle">
                <span>
                  Retrieved <strong className="text-ink font-mono">{results.total_results}</strong> passages for{' '}
                  <span className="italic text-ink">"{results.query}"</span>
                </span>
                <span className="font-mono uppercase">Method: {results.retrieval_method_used}</span>
              </div>

              {results.results.length === 0 ? (
                <div className="bg-surface border border-hairline rounded-lg p-10 text-center text-sm text-ink-subtle">
                  No matching passages found for "{results.query}". Try using specific keywords present in the document
                  or clicking one of the suggested course terms above.
                </div>
              ) : (
                <div className="space-y-3">
                  {results.results.map((item, idx) => (
                    <article
                      key={item.chunk_id || idx}
                      className="bg-surface border border-hairline rounded-lg p-5 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <BookOpen className="w-4 h-4 text-cobalt-700 shrink-0" />
                          <span className="text-sm font-semibold text-ink truncate">
                            {item.document_title}
                          </span>
                          {item.page_number && (
                            <span className="px-2 py-0.5 bg-paper border border-hairline rounded font-mono text-[11px] text-ink-muted shrink-0">
                              Page {item.page_number}
                            </span>
                          )}
                          {item.topic_label && (
                            <span className="px-2 py-0.5 bg-cobalt-50 text-cobalt-700 rounded text-[11px] font-medium shrink-0">
                              {item.topic_label}
                            </span>
                          )}
                        </div>

                        <span className="font-mono text-xs text-ink-subtle tabular-nums">
                          Cosine {item.similarity_score.toFixed(3)}
                        </span>
                      </div>

                      <blockquote className="font-serif text-[16px] leading-[1.7] text-ink bg-paper/70 p-4 rounded-md border-l-2 border-cobalt-700 whitespace-pre-line">
                        {highlightMatches(item.passage, results.query)}
                      </blockquote>

                      <div className="flex items-center justify-end">
                        <button
                          type="button"
                          onClick={() => {
                            setReaderDocId(item.document_id);
                            setReaderPage(item.page_number);
                            setReaderSnippet(item.passage);
                          }}
                          className="text-xs font-semibold text-cobalt-700 hover:underline"
                        >
                          Open surrounding pages in reader →
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="p-3.5 rounded-md bg-paper border border-hairline text-xs text-ink-muted flex items-start gap-2.5">
            <Info className="w-4 h-4 text-cobalt-700 shrink-0 mt-0.5" />
            <div>
              <strong className="text-ink">Retrieval Formulation:</strong> Lexical ranking uses unigram + bigram{' '}
              <span className="font-mono">TF-IDF</span> cosine similarity with sublinear term scaling. When dense
              Sentence-BERT (<span className="font-mono">all-MiniLM-L6-v2</span>) is enabled, hybrid ranking fuses
              both channels via <span className="font-mono">0.5 · norm(TF-IDF) + 0.5 · norm(Dense)</span>.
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
