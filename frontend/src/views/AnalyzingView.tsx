import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react';
import { getReportStatus } from '../api/medilo';
import { getUiStrings } from '../i18n/translations';
import type { Language } from '../types/medilo';

interface AnalyzingViewProps {
  reportId: string | null;
  uploadError?: string | null;
  language?: Language;
  onReady: () => void;
  onReset: () => void;
}

const MIN_DISPLAY_MS = 2200;

function getStepIndex(status: string, hasReportId: boolean): number {
  if (!hasReportId) return 0;
  const keys = ['Initializing', 'Extracting', 'Indexing', 'Analyzing', 'Synthesizing'];
  const idx = keys.findIndex((k) => status.toLowerCase().includes(k.toLowerCase()));
  return idx >= 0 ? idx : 1;
}

export function AnalyzingView({
  reportId,
  uploadError = null,
  language = 'en',
  onReady,
  onReset,
}: AnalyzingViewProps) {
  const [statusText, setStatusText] = useState('Initializing...');
  const [error, setError] = useState<string | null>(null);
  const [backendReady, setBackendReady] = useState(false);
  const [displayPct, setDisplayPct] = useState(8);
  const mountTimeRef = useRef<number>(0);
  const readyFiredRef = useRef(false);

  const ui = getUiStrings(language);
  const pipelineSteps = [
    ui.stepUploading,
    ui.stepExtracting,
    ui.stepIndexing,
    ui.stepAnalyzing,
    ui.stepSynthesizing,
  ];

  useEffect(() => {
    if (!reportId) return;
    let active = true;
    const poll = async () => {
      try {
        const res = await getReportStatus(reportId);
        if (!active) return;

        if (res.status?.startsWith('Error:')) {
          setError(res.status);
          return;
        }
        setStatusText(res.status || 'Processing...');
        if (res.ready) {
          setBackendReady(true);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to check analysis status.');
      }
    };

    poll();
    const timer = setInterval(poll, 650);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [reportId]);

  const activeError = uploadError || error;
  const activeIndex = backendReady ? pipelineSteps.length - 1 : getStepIndex(statusText, Boolean(reportId));
  const stageTargetPct = Math.round(((activeIndex + 1) / pipelineSteps.length) * 90);

  useEffect(() => {
    if (activeError) return;
    if (!mountTimeRef.current) {
      mountTimeRef.current = Date.now();
    }
    const interval = window.setInterval(() => {
      const elapsed = Date.now() - mountTimeRef.current;
      const timePct = Math.min(92, (elapsed / MIN_DISPLAY_MS) * 92);
      const target = backendReady ? 100 : Math.min(90, Math.max(stageTargetPct, timePct));

      setDisplayPct((prev) => {
        const next = prev + (target - prev) * 0.24;
        if (backendReady && elapsed >= MIN_DISPLAY_MS && next >= 98.5) {
          if (!readyFiredRef.current) {
            readyFiredRef.current = true;
            window.setTimeout(onReady, 180);
          }
          return 100;
        }
        return Math.min(100, Math.max(prev, next));
      });
    }, 50);

    return () => window.clearInterval(interval);
  }, [activeError, backendReady, onReady, stageTargetPct]);

  const roundedPct = Math.round(displayPct);
  const currentStepLabel =
    roundedPct >= 100
      ? language === 'hi'
        ? 'रिपोर्ट तैयार है'
        : 'Report ready'
      : pipelineSteps[activeIndex];

  return (
    <motion.section
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -10 }}
      transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
      className="mx-auto flex min-h-[62vh] max-w-5xl items-center"
    >
      <div className="w-full max-w-xl space-y-6">
        <div className="space-y-2">
          <h1 className="font-display text-3xl font-semibold tracking-[-0.03em] text-[#0b0c0e] sm:text-4xl">
            {ui.scanningTitle}
          </h1>
          <p className="text-sm font-medium text-[#5d6470]">
            {reportId ? (
              <span className="font-mono text-xs text-[#5d6470]">
                #{reportId.slice(0, 8).toUpperCase()}
              </span>
            ) : (
              ' '
            )}
          </p>
        </div>

        {activeError ? (
          <div className="observatory-card space-y-4 rounded-2xl border-[#dc2626]/40 bg-[#fef2f2] p-6">
            <div className="flex items-start gap-3 text-[#991b1b]">
              <AlertTriangle className="mt-0.5 h-6 w-6 shrink-0 text-[#dc2626]" />
              <div>
                <p className="font-display text-lg font-semibold">Analysis interrupted</p>
                <p className="mt-1 text-sm text-[#b91c1c]">{activeError}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={onReset}
              className="min-h-[48px] rounded-xl bg-[#0b0c0e] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#1f2de6]"
            >
              Upload another report
            </button>
          </div>
        ) : (
          <div className="observatory-card space-y-5 rounded-2xl p-6 sm:p-7">
            <div className="flex items-center justify-between gap-4">
              <div className="flex min-w-0 items-center gap-3">
                {roundedPct >= 100 ? (
                  <CheckCircle2 className="h-5 w-5 shrink-0 text-[#059669]" />
                ) : (
                  <Loader2 className="h-5 w-5 shrink-0 animate-spin text-[#1f2de6]" />
                )}
                <AnimatePresence mode="wait">
                  <motion.span
                    key={currentStepLabel}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -6 }}
                    transition={{ duration: 0.22 }}
                    className="truncate text-base font-semibold text-[#0b0c0e]"
                  >
                    {currentStepLabel}
                  </motion.span>
                </AnimatePresence>
              </div>

              <span className="shrink-0 font-mono text-sm font-bold text-[#1f2de6]">
                {roundedPct}%
              </span>
            </div>

            <div className="h-2 w-full overflow-hidden rounded-full bg-[#e2e5ea]">
              <div
                className="h-full rounded-full bg-[#1f2de6] transition-[width] duration-75 ease-out"
                style={{ width: `${roundedPct}%` }}
              />
            </div>

            <div className="flex items-center gap-2">
              {pipelineSteps.map((step, idx) => {
                const done = idx < activeIndex || roundedPct >= 100;
                const current = idx === activeIndex && roundedPct < 100;
                return (
                  <span
                    key={step}
                    className={`h-1.5 flex-1 rounded-full transition-colors duration-300 ${
                      done
                        ? 'bg-[#059669]'
                        : current
                          ? 'animate-pulse bg-[#1f2de6]'
                          : 'bg-[#e2e5ea]'
                    }`}
                  />
                );
              })}
            </div>
          </div>
        )}
      </div>
    </motion.section>
  );
}
