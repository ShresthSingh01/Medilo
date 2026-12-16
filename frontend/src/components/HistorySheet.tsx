import { useEffect, useState } from 'react';
import { Clock, FileText, FolderOpen, Lock, Trash2, TrendingUp, X } from 'lucide-react';
import { deleteReport, getUserHistory, getUserTrends } from '../api/medilo';
import type { AuthUser, BiomarkerTrendSeries, HistoryItem, Language } from '../types/medilo';
import { TrendsPanel } from './TrendsPanel';

interface HistorySheetProps {
  open: boolean;
  user: AuthUser | null;
  language: Language;
  onClose: () => void;
  onOpenReport: (reportId: string) => void;
}

export function HistorySheet({
  open,
  user,
  language,
  onClose,
  onOpenReport,
}: HistorySheetProps) {
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'reports' | 'trends'>('reports');
  const [trendSeries, setTrendSeries] = useState<BiomarkerTrendSeries[]>([]);
  const [trendReportCount, setTrendReportCount] = useState(0);
  const [trendsLoading, setTrendsLoading] = useState(false);
  const [trendsError, setTrendsError] = useState<string | null>(null);
  const isHi = language === 'hi';

  useEffect(() => {
    if (!open || !user) return;
    let active = true;
    const loadHistory = async () => {
      setLoading(true);
      setError(null);
      try {
        const list = await getUserHistory();
        if (active) setItems(list);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : 'Unable to load history.');
      } finally {
        if (active) setLoading(false);
      }
    };
    const loadTrends = async () => {
      setTrendsLoading(true);
      setTrendsError(null);
      try {
        const res = await getUserTrends();
        if (active) {
          setTrendSeries(res.series || []);
          setTrendReportCount(res.reportCount || 0);
        }
      } catch (err) {
        if (active) setTrendsError(err instanceof Error ? err.message : 'Unable to load trends.');
      } finally {
        if (active) setTrendsLoading(false);
      }
    };
    void loadHistory();
    void loadTrends();
    return () => {
      active = false;
    };
  }, [open, user]);

  if (!open || !user) return null;

  const handleDelete = async (reportId: string) => {
    try {
      await deleteReport(reportId);
      setItems((prev) => prev.filter((item) => item.reportId !== reportId));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete report.');
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#0b0c0e]/40 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={isHi ? 'रिपोर्ट इतिहास शीट' : 'Report History Sheet'}
    >
      <div className="flex h-full w-full max-w-lg flex-col border-l border-[#d0d5dd] bg-[#eef0f3] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#d0d5dd] bg-white px-6 py-4">
          <div>
            <h2 className="font-display text-xl font-semibold text-[#0b0c0e]">
              {isHi ? `${user.displayName} का रिपोर्ट इतिहास` : `${user.displayName}'s History Sheet`}
            </h2>
            <p className="text-xs text-[#5d6470]">
              {isHi
                ? 'आपके खाते में अलग से सहेजी गई सभी रिपोर्ट'
                : 'Reports stored separately for your account'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close history"
            className="rounded-lg p-1.5 text-[#5d6470] hover:bg-[#eef0f3] hover:text-[#0b0c0e]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex items-center gap-2 border-b border-[#d0d5dd] bg-[#f8f9fb] px-6 py-2.5">
          <button
            type="button"
            onClick={() => setActiveTab('reports')}
            className={`inline-flex min-h-[38px] flex-1 items-center justify-center gap-1.5 rounded-xl text-xs font-bold transition-colors ${
              activeTab === 'reports'
                ? 'bg-[#1f2de6] text-white shadow-sm'
                : 'border border-[#d0d5dd] bg-white text-[#5d6470] hover:text-[#0b0c0e]'
            }`}
          >
            <FileText className="h-3.5 w-3.5" />
            {isHi ? `रिपोर्ट (${items.length})` : `Saved Reports (${items.length})`}
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('trends')}
            className={`inline-flex min-h-[38px] flex-1 items-center justify-center gap-1.5 rounded-xl text-xs font-bold transition-colors ${
              activeTab === 'trends'
                ? 'bg-[#1f2de6] text-white shadow-sm'
                : 'border border-[#d0d5dd] bg-white text-[#5d6470] hover:text-[#0b0c0e]'
            }`}
          >
            <TrendingUp className="h-3.5 w-3.5" />
            {isHi ? 'स्वास्थ्य ट्रेंड' : 'Health Trends'}
          </button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {activeTab === 'trends' ? (
            <TrendsPanel
              series={trendSeries}
              reportCount={trendReportCount}
              loading={trendsLoading}
              error={trendsError}
              language={language}
              onOpenReport={(rid) => {
                onOpenReport(rid);
                onClose();
              }}
            />
          ) : (
            <>
              {loading && (
                <p className="py-10 text-center text-sm font-medium text-[#5d6470]">
                  {isHi ? 'इतिहास लोड हो रहा है...' : 'Loading your history...'}
                </p>
              )}

              {error && (
                <div className="rounded-xl border border-[#dc2626]/30 bg-[#fef2f2] p-3 text-xs font-semibold text-[#991b1b]">
                  {error}
                </div>
              )}

              {!loading && items.length === 0 && (
                <div className="observatory-card rounded-2xl bg-white p-8 text-center">
                  <FileText className="mx-auto h-8 w-8 text-[#1f2de6]/60" />
                  <p className="mt-3 font-display text-base font-semibold text-[#0b0c0e]">
                    {isHi ? 'अभी कोई रिपोर्ट नहीं है' : 'No saved reports yet'}
                  </p>
                  <p className="mt-1 text-xs text-[#5d6470]">
                    {isHi
                      ? 'जब आप कोई PDF जांचेंगे, तो वह यहाँ आपकी शीट में जुड़ जाएगी।'
                      : 'Analyze any lab PDF or sample report to see it listed here.'}
                  </p>
                </div>
              )}

              {items.map((item) => (
                <div
                  key={item.reportId}
                  className="observatory-card space-y-3 rounded-2xl bg-white p-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate font-display text-base font-semibold text-[#0b0c0e]">
                        {item.patientName}
                      </p>
                      <p className="truncate text-xs text-[#5d6470]">{item.filename}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {item.privacyMode && item.privacyMode !== 'standard' && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-[#1f2de6]/25 bg-[#eef2ff] px-2 py-0.5 text-[10px] font-bold text-[#1f2de6]">
                          <Lock className="h-2.5 w-2.5" />
                          {item.privacyMode === 'local_only' ? 'LOCAL' : 'PII'}
                        </span>
                      )}
                      <span className="rounded-full border border-[#d0d5dd] bg-[#eef0f3] px-2.5 py-0.5 font-mono text-[11px] font-semibold uppercase text-[#3e434d]">
                        {item.language}
                      </span>
                    </div>
                  </div>

              <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold">
                {item.urgentCount > 0 && (
                  <span className="rounded-full bg-[#fef2f2] px-2.5 py-0.5 text-[#dc2626]">
                    {item.urgentCount} {isHi ? 'तुरंत ध्यान' : 'Urgent'}
                  </span>
                )}
                {item.attentionCount > 0 && (
                  <span className="rounded-full bg-[#fffbeb] px-2.5 py-0.5 text-[#d97706]">
                    {item.attentionCount} {isHi ? 'ध्यान दें' : 'Attention'}
                  </span>
                )}
                <span className="rounded-full bg-[#ecfdf5] px-2.5 py-0.5 text-[#059669]">
                  {item.normalCount} {isHi ? 'सामान्य' : 'Normal'}
                </span>
                <span className="ml-auto inline-flex items-center gap-1 text-[#5d6470]">
                  <Clock className="h-3 w-3" />
                  {item.createdAt ? item.createdAt.slice(0, 16) : ''}
                </span>
              </div>

              <div className="flex items-center gap-2 border-t border-[#e2e5ea] pt-2.5">
                <button
                  type="button"
                  onClick={() => {
                    onOpenReport(item.reportId);
                    onClose();
                  }}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-[#1f2de6] px-3 py-2 text-xs font-semibold text-white hover:bg-[#1723bd]"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  {isHi ? 'रिपोर्ट खोलें' : 'Open Report'}
                </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(item.reportId)}
                    aria-label="Delete saved report"
                    className="inline-flex items-center justify-center rounded-xl border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-xs font-semibold text-[#dc2626] hover:bg-[#fee2e2]"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
