import { useEffect, useMemo, useRef, useState } from 'react';
import { FileText, Search, X } from 'lucide-react';
import { getReportSources } from '../api/medilo';
import type { Language, ReportSourcePage } from '../types/medilo';

interface SourceDrawerProps {
  open: boolean;
  reportId: string;
  initialPage?: number | null;
  highlightSnippet?: string | null;
  language: Language;
  onClose: () => void;
}

function normalizeForMatch(text: string): string {
  return text.toLowerCase().replace(/\.\.\.$/, '').replace(/\s+/g, ' ').trim();
}

export function SourceDrawer({
  open,
  reportId,
  initialPage,
  highlightSnippet,
  language,
  onClose,
}: SourceDrawerProps) {
  const isHi = language === 'hi';
  const [pages, setPages] = useState<ReportSourcePage[]>([]);
  const [filename, setFilename] = useState<string>('Medical Report');
  const [selectedPage, setSelectedPage] = useState<number | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadedReportRef = useRef<string | null>(null);
  const highlightRef = useRef<HTMLLIElement | null>(null);

  useEffect(() => {
    if (!open || !reportId) return;
    let active = true;

    const load = async () => {
      if (loadedReportRef.current === reportId && pages.length > 0) return;
      setLoading(true);
      setError(null);
      try {
        const res = await getReportSources(reportId);
        if (!active) return;
        setPages(res.pages || []);
        setFilename(res.filename || 'Medical Report');
        loadedReportRef.current = reportId;
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load report pages.');
        }
      } finally {
        if (active) setLoading(false);
      }
    };

    void load();
    return () => {
      active = false;
    };
  }, [open, reportId, pages.length]);

  const activePage =
    selectedPage && pages.some((p) => p.page === selectedPage)
      ? selectedPage
      : initialPage && pages.some((p) => p.page === initialPage)
        ? initialPage
        : pages[0]?.page ?? 1;

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (open && highlightRef.current) {
      highlightRef.current.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
  }, [open, activePage, highlightSnippet, pages]);

  const currentPageObj = useMemo(
    () => pages.find((p) => p.page === activePage) || pages[0] || null,
    [pages, activePage]
  );

  const snippetNeedle = useMemo(
    () => normalizeForMatch(highlightSnippet || '').slice(0, 64),
    [highlightSnippet]
  );
  const searchNeedle = useMemo(() => normalizeForMatch(searchQuery), [searchQuery]);

  const firstMatchIdx = useMemo(() => {
    if (!currentPageObj) return -1;
    return currentPageObj.lines.findIndex((line) => {
      const normLine = normalizeForMatch(line);
      const matchesSnippet = Boolean(
        snippetNeedle &&
          snippetNeedle.length >= 6 &&
          (normLine.includes(snippetNeedle) || snippetNeedle.includes(normLine.slice(0, 32)))
      );
      const matchesSearch = Boolean(searchNeedle && normLine.includes(searchNeedle));
      return matchesSnippet || matchesSearch;
    });
  }, [currentPageObj, snippetNeedle, searchNeedle]);

  if (!open) return null;

  const handleClose = () => {
    setSelectedPage(null);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#0b0c0e]/45 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={isHi ? 'मूल रिपोर्ट पृष्ठ दर्शक' : 'Source Evidence Drawer'}
      onClick={handleClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-2xl flex-col border-l border-[#d0d5dd] bg-[#eef0f3] shadow-2xl"
      >
        <div className="flex items-center justify-between gap-3 border-b border-[#d0d5dd] bg-white px-6 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <FileText className="h-5 w-5 shrink-0 text-[#1f2de6]" />
              <h2 className="truncate font-display text-lg font-bold text-[#0b0c0e]">
                {isHi ? 'मूल रिपोर्ट प्रमाण' : 'Source Page Evidence'}
              </h2>
            </div>
            <p className="truncate text-xs text-[#5d6470]">{filename}</p>
          </div>

          <button
            type="button"
            onClick={handleClose}
            aria-label="Close source drawer"
            className="rounded-lg border border-[#d0d5dd] p-2 text-[#5d6470] hover:border-[#1f2de6] hover:text-[#0b0c0e]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#d0d5dd] bg-[#f8f9fb] px-6 py-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {pages.map((p) => (
              <button
                key={p.page}
                type="button"
                onClick={() => setSelectedPage(p.page)}
                className={`min-h-[36px] rounded-lg border px-3 text-xs font-bold transition-colors ${
                  (currentPageObj?.page ?? 1) === p.page
                    ? 'border-[#1f2de6] bg-[#1f2de6] text-white'
                    : 'border-[#d0d5dd] bg-white text-[#5d6470] hover:border-[#1f2de6] hover:text-[#0b0c0e]'
                }`}
              >
                {isHi ? `पृष्ठ ${p.page}` : `Page ${p.page}`}
              </button>
            ))}
          </div>

          <label className="relative flex items-center">
            <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-[#5d6470]" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={isHi ? 'पृष्ठ में खोजें...' : 'Filter lines...'}
              className="min-h-[36px] w-44 rounded-lg border border-[#d0d5dd] bg-white pl-8 pr-2.5 text-xs text-[#0b0c0e] placeholder-[#5d6470] focus:border-[#1f2de6]"
            />
          </label>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          {loading && (
            <p className="py-10 text-center text-sm font-semibold text-[#5d6470]">
              {isHi ? 'मूल पृष्ठ लोड हो रहे हैं...' : 'Loading extracted report pages...'}
            </p>
          )}

          {error && (
            <div className="rounded-xl border border-[#fecaca] bg-[#fef2f2] p-4 text-sm font-semibold text-[#991b1b]">
              {error}
            </div>
          )}

          {!loading && !error && !currentPageObj && (
            <div className="rounded-2xl border border-[#d0d5dd] bg-white p-6 text-center text-sm text-[#5d6470]">
              {isHi
                ? 'इस रिपोर्ट के लिए मूल पृष्ठ टेक्स्ट उपलब्ध नहीं है।'
                : 'No extracted page lines are available for this report.'}
            </div>
          )}

          {!loading && currentPageObj && (
            <div className="observatory-card rounded-2xl bg-white p-5">
              <div className="mb-3 flex items-center justify-between border-b border-[#e2e5ea] pb-2.5">
                <span className="font-display text-sm font-bold text-[#1f2de6]">
                  {isHi ? `पृष्ठ ${currentPageObj.page}` : `Page ${currentPageObj.page}`}
                </span>
                {snippetNeedle && (
                  <span className="rounded-full bg-[#fef3c7] px-2.5 py-0.5 text-[11px] font-semibold text-[#92400e]">
                    {isHi ? 'उद्धृत पंक्ति हाइलाइट है' : 'Cited line highlighted'}
                  </span>
                )}
              </div>
              <ul className="space-y-1.5 font-mono text-xs leading-relaxed text-[#0b0c0e]">
                {currentPageObj.lines.map((line, idx) => {
                  const normLine = normalizeForMatch(line);
                  const matchesSnippet = Boolean(
                    snippetNeedle &&
                      snippetNeedle.length >= 6 &&
                      (normLine.includes(snippetNeedle) || snippetNeedle.includes(normLine.slice(0, 32)))
                  );
                  const matchesSearch = Boolean(searchNeedle && normLine.includes(searchNeedle));
                  const highlighted = matchesSnippet || matchesSearch;
                  const assignRef = idx === firstMatchIdx;

                  return (
                    <li
                      key={`${currentPageObj.page}-${idx}`}
                      ref={assignRef ? highlightRef : undefined}
                      className={`rounded-lg px-3 py-1.5 transition-colors ${
                        highlighted
                          ? 'border border-[#f59e0b] bg-[#fef3c7] font-semibold text-[#0b0c0e]'
                          : 'hover:bg-[#f8fafc]'
                      }`}
                    >
                      <span className="mr-2 select-none text-[10px] text-[#8e8f92]">
                        {String(idx + 1).padStart(2, '0')}
                      </span>
                      {highlighted ? <mark className="bg-transparent text-inherit">{line}</mark> : line}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
