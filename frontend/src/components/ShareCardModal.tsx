import { motion, AnimatePresence } from 'framer-motion';
import { Printer, X, CheckCircle2, AlertTriangle } from 'lucide-react';
import { getUiStrings } from '../i18n/translations';
import type { Language, ReportData } from '../types/medilo';

interface ShareCardModalProps {
  open: boolean;
  onClose: () => void;
  reportId: string;
  data: ReportData;
  language?: Language;
}

export function ShareCardModal({ open, onClose, reportId, data, language = 'en' }: ShareCardModalProps) {
  const ui = getUiStrings(language);
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0b0c0e]/65 p-4"
          onClick={onClose}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.94, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 8 }}
            transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
            onClick={(e) => e.stopPropagation()}
            className="observatory-card w-full max-w-xl rounded-2xl bg-white p-6 sm:p-8"
          >
            <div className="flex items-start justify-between gap-4 border-b border-[#d0d5dd] pb-5">
              <div>
                <h2 className="font-display text-2xl font-bold text-[#0b0c0e]">
                  {data.patient_info?.name || 'Patient Health Snapshot'}
                </h2>
                <p className="mt-1 text-sm text-[#5d6470]">
                  {data.patient_info?.age} · {data.patient_info?.gender} ·{' '}
                  {data.patient_info?.date || 'Today'} ·{' '}
                  <span className="font-mono font-semibold text-[#1f2de6]">
                    #{reportId.slice(0, 8).toUpperCase()}
                  </span>
                </p>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close share card"
                className="no-print flex h-10 w-10 items-center justify-center rounded-xl border border-[#d0d5dd] text-[#5d6470] hover:border-[#1f2de6] hover:text-[#0b0c0e]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-5 space-y-5">
              <div className="rounded-xl border border-[#d0d5dd] bg-[#eef0f3] p-4">
                <p className="text-base leading-relaxed text-[#0b0c0e]">
                  {data.narrative_summary}
                </p>
              </div>

              {data.clinical_metrics?.length > 0 && (
                <div className="space-y-2.5">
                  <p className="text-sm font-bold text-[#5d6470]">{ui.keyBiomarkers}</p>
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {data.clinical_metrics.slice(0, 4).map((m, idx) => {
                      const isFlagged = m.status?.toLowerCase() !== 'green';
                      return (
                        <div
                          key={`${m.label}-${idx}`}
                          className="flex items-center justify-between rounded-xl border border-[#d0d5dd] bg-[#f8f9fb] px-3.5 py-2.5"
                        >
                          <span className="flex items-center gap-2 text-sm font-semibold text-[#0b0c0e]">
                            {isFlagged ? (
                              <AlertTriangle className="h-4 w-4 text-[#D97706]" />
                            ) : (
                              <CheckCircle2 className="h-4 w-4 text-[#1f2de6]" />
                            )}
                            {m.label}
                          </span>
                          <span className="font-mono text-sm font-bold text-[#1f2de6]">
                            {m.value_badge}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            <div className="no-print mt-6 flex items-center justify-end gap-3 border-t border-[#d0d5dd] pt-5">
              <button
                type="button"
                onClick={onClose}
                className="min-h-[46px] rounded-xl border border-[#d0d5dd] px-4 py-2 text-sm font-bold text-[#5d6470] hover:bg-[#eef0f3]"
              >
                {ui.close}
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex min-h-[46px] items-center gap-2 rounded-xl bg-[#1f2de6] px-5 py-2 text-sm font-bold text-white hover:bg-[#1723bd]"
              >
                <Printer className="h-4 w-4" />
                {ui.printSavePdf}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
