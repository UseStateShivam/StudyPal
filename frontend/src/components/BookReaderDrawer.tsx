import React, { useEffect, useState } from 'react';
import { api, openDocumentFile } from '../lib/api';
import { DocumentChunksPage } from '../types';
import { X, ChevronLeft, ChevronRight, ExternalLink, BookOpen, List } from 'lucide-react';

interface BookReaderDrawerProps {
  documentId: string | null;
  initialPage?: number;
  highlightSnippet?: string;
  onClose: () => void;
}

export const BookReaderDrawer: React.FC<BookReaderDrawerProps> = ({
  documentId,
  initialPage,
  highlightSnippet,
  onClose,
}) => {
  const [data, setData] = useState<DocumentChunksPage | null>(null);
  const [pageFilter, setPageFilter] = useState<number | undefined>(initialPage);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [showToc, setShowToc] = useState(false);
  const [jumpPageInput, setJumpPageInput] = useState(initialPage ? String(initialPage) : '');

  useEffect(() => {
    setPageFilter(initialPage);
    setOffset(0);
    setJumpPageInput(initialPage ? String(initialPage) : '');
  }, [documentId, initialPage]);

  useEffect(() => {
    if (!documentId) return;
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      try {
        const params: Record<string, number> = { limit: 15, offset };
        if (pageFilter !== undefined) {
          params.page = pageFilter;
        }
        const res = await api.get<DocumentChunksPage>(`/documents/${documentId}/chunks`, { params });
        if (!cancelled) {
          setData(res.data);
        }
      } catch (e) {
        console.error(e);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, [documentId, pageFilter, offset]);

  if (!documentId) return null;

  const snippetKey = highlightSnippet
    ? highlightSnippet.replace(/\.\.\.$/, '').trim().slice(0, 60).toLowerCase()
    : '';

  const handleJumpToPage = (e: React.FormEvent) => {
    e.preventDefault();
    const p = parseInt(jumpPageInput, 10);
    if (!Number.isNaN(p) && p >= 1) {
      setPageFilter(p);
      setOffset(0);
      setShowToc(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-ink/30">
      <div className="w-full max-w-2xl bg-surface h-full border-l border-hairline flex flex-col shadow-xl">
        {/* Header */}
        <div className="px-6 py-4 border-b border-hairline bg-paper flex items-center justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-xs text-ink-subtle font-medium">
              <BookOpen className="w-3.5 h-3.5 text-cobalt-700" />
              <span>Source Reader</span>
              {data?.total_pages && (
                <span className="font-mono">· {data.total_pages} pages</span>
              )}
            </div>
            <h2 className="text-base font-semibold text-ink truncate mt-0.5">
              {data?.original_filename || 'Loading document...'}
            </h2>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {data && data.toc.length > 0 && (
              <button
                type="button"
                onClick={() => setShowToc(!showToc)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md border transition ${
                  showToc
                    ? 'bg-cobalt-50 text-cobalt-700 border-cobalt-100'
                    : 'bg-surface text-ink-muted border-hairline hover:text-ink'
                }`}
              >
                <List className="w-3.5 h-3.5" />
                Contents ({data.toc.length})
              </button>
            )}
            <button
              type="button"
              onClick={() => openDocumentFile(documentId)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md border border-hairline bg-surface text-ink-muted hover:text-ink transition"
              title="Open original PDF in browser tab"
            >
              <ExternalLink className="w-3.5 h-3.5" />
              Open PDF
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-md text-ink-subtle hover:text-ink hover:bg-rail transition"
              aria-label="Close reader"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Navigation / Page jump bar */}
        <div className="px-6 py-2.5 border-b border-hairline bg-surface flex flex-wrap items-center justify-between gap-3 text-xs">
          <form onSubmit={handleJumpToPage} className="flex items-center gap-2">
            <label htmlFor="reader-page-input" className="text-ink-subtle font-medium">
              Go to page:
            </label>
            <input
              id="reader-page-input"
              type="number"
              min={1}
              max={data?.total_pages || undefined}
              value={jumpPageInput}
              onChange={(e) => setJumpPageInput(e.target.value)}
              placeholder="e.g. 12"
              className="w-20 px-2 py-1 border border-hairline rounded text-xs font-mono bg-paper focus:outline-none focus:border-cobalt-600"
            />
            <button
              type="submit"
              className="px-2.5 py-1 rounded bg-rail hover:bg-hairline text-ink font-medium transition"
            >
              Jump
            </button>
            {pageFilter !== undefined && (
              <button
                type="button"
                onClick={() => {
                  setPageFilter(undefined);
                  setOffset(0);
                  setJumpPageInput('');
                }}
                className="text-cobalt-700 hover:underline ml-1"
              >
                Show from start
              </button>
            )}
          </form>

          {pageFilter === undefined && data && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - 15))}
                className="inline-flex items-center px-2 py-1 border border-hairline rounded disabled:opacity-40 hover:bg-paper"
              >
                <ChevronLeft className="w-3.5 h-3.5" /> Prev
              </button>
              <span className="font-mono text-ink-subtle">
                {offset + 1}–{Math.min(offset + data.chunks.length, data.total_chunks)} of {data.total_chunks}
              </span>
              <button
                type="button"
                disabled={offset + 15 >= data.total_chunks}
                onClick={() => setOffset(offset + 15)}
                className="inline-flex items-center px-2 py-1 border border-hairline rounded disabled:opacity-40 hover:bg-paper"
              >
                Next <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 bg-paper">
          {showToc && data && data.toc.length > 0 ? (
            <div className="bg-surface border border-hairline rounded-lg divide-y divide-hairline">
              <div className="px-4 py-2.5 text-xs font-semibold text-ink-muted uppercase tracking-wider bg-rail/60">
                Table of Contents
              </div>
              {data.toc.map((item, idx) => (
                <button
                  key={`${item.page}-${idx}`}
                  type="button"
                  onClick={() => {
                    setPageFilter(item.page);
                    setJumpPageInput(String(item.page));
                    setShowToc(false);
                  }}
                  className="w-full text-left px-4 py-2.5 hover:bg-paper flex items-center justify-between gap-4 transition text-sm"
                  style={{ paddingLeft: `${Math.min(item.level - 1, 3) * 16 + 16}px` }}
                >
                  <span className="text-ink truncate">{item.title}</span>
                  <span className="font-mono text-xs text-ink-subtle shrink-0">p. {item.page}</span>
                </button>
              ))}
            </div>
          ) : loading ? (
            <div className="py-16 text-center text-sm text-ink-subtle">Loading book passages...</div>
          ) : data && data.chunks.length > 0 ? (
            <div className="space-y-4">
              {data.chunks.map((c) => {
                const isHighlighted =
                  snippetKey.length > 15 && c.text_content.toLowerCase().includes(snippetKey);
                return (
                  <article
                    key={c.id}
                    className={`p-5 rounded-lg border bg-surface transition ${
                      isHighlighted
                        ? 'border-cobalt-600 ring-1 ring-cobalt-600/20 bg-cobalt-50/30'
                        : 'border-hairline'
                    }`}
                  >
                    <div className="flex items-center justify-between text-[11px] font-mono text-ink-subtle mb-2.5">
                      <span>
                        {c.page_number ? `Page ${c.page_number}` : 'Document section'} · Passage #{c.chunk_index + 1}
                      </span>
                      <span>{c.word_count} words</span>
                    </div>
                    <p className="font-serif text-[16px] leading-[1.7] text-ink whitespace-pre-line">
                      {c.text_content}
                    </p>
                  </article>
                );
              })}
            </div>
          ) : (
            <div className="py-16 text-center text-sm text-ink-subtle">
              No extracted passages found for this selection.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
