import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react';
import { getReportStatus } from '../api/medilo';

interface AnalyzingViewProps {
  reportId: string;
  onReady: () => void;
  onReset: () => void;
}

const PIPELINE_STEPS = [
  { key: 'Initializing', label: 'Initializing secure clinical session' },
  { key: 'Extracting', label: 'Extracting lab text via PyMuPDF' },
  { key: 'Indexing', label: 'Indexing reasoning tree in background' },
  { key: 'Analyzing', label: 'Evaluating biomarkers & insights' },
  { key: 'Synthesizing', label: 'Synthesizing Murf AI voice summary' },
];

function getStepIndex(status: string): number {
  const idx = PIPELINE_STEPS.findIndex((s) =>
    status.toLowerCase().includes(s.key.toLowerCase())
  );
  return idx >= 0 ? idx : 0;
}

export function AnalyzingView({ reportId, onReady, onReset }: AnalyzingViewProps) {
  const [statusText, setStatusText] = useState('Initializing...');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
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
          onReady();
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to check analysis status.');
      }
    };

    poll();
    const timer = setInterval(poll, 1200);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [reportId, onReady]);

  const activeIndex = getStepIndex(statusText);
  const progressPct = Math.round(((activeIndex + 1) / PIPELINE_STEPS.length) * 100);

  return (
    <motion.section
      initial={{ opacity: 0, scale: 0.98 }}
      animate={{ opacity: 1, scale: 1 }}
      exit={{ opacity: 0, scale: 0.98 }}
      transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
      className="mx-auto grid max-w-5xl grid-cols-1 items-center gap-10 lg:grid-cols-12"
    >
      <div className="space-y-7 lg:col-span-7">
        <div className="space-y-3">
          <h1 className="font-display text-3xl font-bold text-[#F8FAFC] sm:text-4xl">
            Scanning your clinical report
          </h1>
          <div className="flex items-center gap-4 text-base text-[#94A3B8]">
            <span>
              ID:{' '}
              <span className="font-mono text-sm text-[#2DD4BF]">
                {reportId.slice(0, 8).toUpperCase()}
              </span>
            </span>
            <span className="font-mono text-sm text-[#22D3EE]">{progressPct}%</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800/90">
            <motion.div
              className="h-full rounded-full bg-[#2DD4BF]"
              initial={{ width: '15%' }}
              animate={{ width: `${progressPct}%` }}
              transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
            />
          </div>
        </div>

        {error ? (
          <div className="observatory-card space-y-4 rounded-2xl border-[#FB7185]/40 p-6">
            <div className="flex items-start gap-3 text-[#FECDD3]">
              <AlertTriangle className="mt-0.5 h-6 w-6 shrink-0 text-[#FB7185]" />
              <div>
                <p className="font-display text-lg font-semibold">Analysis interrupted</p>
                <p className="mt-1 text-sm text-[#FDA4AF]">{error}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={onReset}
              className="min-h-[48px] rounded-xl bg-slate-800 px-5 py-2.5 text-sm font-semibold text-[#F8FAFC] hover:bg-slate-700"
            >
              Upload another report
            </button>
          </div>
        ) : (
          <div className="observatory-card space-y-2.5 rounded-2xl p-6">
            {PIPELINE_STEPS.map((step, idx) => {
              const completed = idx < activeIndex;
              const current = idx === activeIndex;
              return (
                <motion.div
                  key={step.key}
                  initial={{ opacity: 0, x: -12 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: idx * 0.06 }}
                  className={`flex items-center gap-4 rounded-xl px-4 py-3.5 transition-all ${
                    current
                      ? 'border border-[#2DD4BF]/40 bg-[#2DD4BF]/10 shadow-sm'
                      : completed
                        ? 'opacity-85'
                        : 'opacity-40'
                  }`}
                >
                  {completed ? (
                    <CheckCircle2 className="h-5 w-5 shrink-0 text-[#34D399]" />
                  ) : current ? (
                    <Loader2 className="h-5 w-5 shrink-0 animate-spin text-[#22D3EE]" />
                  ) : (
                    <span className="mx-1.5 h-2.5 w-2.5 shrink-0 rounded-full bg-slate-600" />
                  )}
                  <span
                    className={`text-base font-medium ${
                      current ? 'text-[#F8FAFC]' : 'text-[#94A3B8]'
                    }`}
                  >
                    {step.label}
                  </span>
                </motion.div>
              );
            })}
          </div>
        )}
      </div>

      <div className="hidden lg:col-span-5 lg:block" />
    </motion.section>
  );
}
