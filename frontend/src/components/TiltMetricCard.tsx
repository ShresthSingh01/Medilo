import { useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import { motion } from 'framer-motion';
import { AlertOctagon, AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, FileText, Volume2 } from 'lucide-react';
import { getUiStrings } from '../i18n/translations';
import type { ClinicalMetric, Language } from '../types/medilo';

interface TiltMetricCardProps {
  metric: ClinicalMetric;
  index: number;
  active: boolean;
  language?: Language;
  onClick: () => void;
  onInspectSource?: (page: number | null, snippet: string | null) => void;
}

function statusStyles(status: string) {
  const s = (status || '').toLowerCase();
  if (s === 'red' || s === 'high' || s === 'low' || s === 'urgent' || s === 'critical' || s === 'abnormal') {
    return {
      dot: 'bg-[#DC2626]',
      badge: 'border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]',
      pill: 'border-[#DC2626] bg-[#DC2626] text-white',
      cardBorder: 'border-[#FECACA]',
      glow: 'rgba(220, 38, 38, 0.08)',
      label: 'Urgent',
      Icon: AlertOctagon,
    };
  }
  if (s === 'yellow' || s === 'amber' || s === 'orange' || s === 'borderline' || s === 'attention') {
    return {
      dot: 'bg-[#D97706]',
      badge: 'border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]',
      pill: 'border-[#D97706] bg-[#D97706] text-white',
      cardBorder: 'border-[#FDE68A]',
      glow: 'rgba(217, 119, 6, 0.08)',
      label: 'Attention',
      Icon: AlertTriangle,
    };
  }
  return {
    dot: 'bg-[#059669]',
    badge: 'border-[#A7F3D0] bg-[#ECFDF5] text-[#065F46]',
    pill: 'border-[#059669] bg-[#059669] text-white',
    cardBorder: '',
    glow: 'rgba(31, 45, 230, 0.07)',
    label: 'Normal',
    Icon: CheckCircle2,
  };
}

function splitValueAndRange(valueBadge: string, referenceRange?: string | null) {
  const raw = (valueBadge || '').trim();
  const match = raw.match(/^(.+?)\s*\((?:Normal|Ref(?:erence)?|Target|सामान्य)\s*:\s*([^)]+)\)\s*$/i);
  if (match) {
    return {
      reading: match[1].trim(),
      targetRange: referenceRange || match[2].trim(),
    };
  }
  return {
    reading: raw,
    targetRange: referenceRange || null,
  };
}

export function TiltMetricCard({
  metric,
  index,
  active,
  language = 'en',
  onClick,
  onInspectSource,
}: TiltMetricCardProps) {
  const cardRef = useRef<HTMLDivElement>(null);
  const [spot, setSpot] = useState({ mx: 50, my: 50, hovered: false });
  const [showEvidence, setShowEvidence] = useState(false);

  const ui = getUiStrings(language);
  const st = statusStyles(metric.status);
  const localizedLabel =
    st.label === 'Urgent'
      ? ui.statusUrgent
      : st.label === 'Attention'
        ? ui.statusAttention
        : ui.statusNormal;
  const SignalIcon = st.Icon;
  const { reading, targetRange } = splitValueAndRange(metric.value_badge, metric.reference_range);
  const hasEvidence = Boolean(metric.source_snippet || metric.verified === false);

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    if (!cardRef.current) return;
    const rect = cardRef.current.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * 100;
    const py = ((e.clientY - rect.top) / rect.height) * 100;
    setSpot({ mx: px, my: py, hovered: true });
  };

  const handleMouseLeave = () => {
    setSpot((s) => ({ ...s, hovered: false }));
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onClick();
    }
  };

  return (
    <motion.div
      ref={cardRef}
      role="button"
      tabIndex={0}
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: Math.min(0.4, index * 0.05), duration: 0.36, ease: [0.22, 1, 0.36, 1] }}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      onKeyDown={handleKeyDown}
      onClick={onClick}
      className={`observatory-card relative flex cursor-pointer flex-col justify-between gap-4 overflow-hidden rounded-2xl p-6 text-left ${
        active ? 'border-[#1f2de6] ring-2 ring-[#1f2de6]/20' : st.cardBorder
      }`}
    >
      {/* Cursor Spotlight */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 transition-opacity duration-300"
        style={{
          opacity: spot.hovered || active ? 1 : 0,
          background: `radial-gradient(300px circle at ${spot.mx}% ${spot.my}%, ${st.glow}, transparent 65%)`,
        }}
      />

      <div className="relative z-10 space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className={`h-3 w-3 shrink-0 rounded-full ${st.dot}`} />
            <h3 className="font-display text-lg font-semibold text-[#0b0c0e]">{metric.label}</h3>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${st.pill}`}
            >
              <SignalIcon className="h-3.5 w-3.5" />
              {localizedLabel}
            </span>
            <span
              className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition-colors ${
                active
                  ? 'border-[#1f2de6] bg-[#eef2ff] text-[#1f2de6]'
                  : 'border-[#d0d5dd] bg-[#eef0f3] text-[#5d6470]'
              }`}
            >
              <Volume2 className={`h-4 w-4 ${active ? 'animate-pulse' : ''}`} />
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2 rounded-xl border border-[#d0d5dd] bg-[#eef0f3] p-3">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#5d6470]">
              {ui.yourReading}
            </p>
            <p className="mt-0.5 font-mono text-sm font-bold text-[#0b0c0e]">{reading}</p>
          </div>
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#5d6470]">
              {ui.shouldBeRange}
            </p>
            <p className="mt-0.5 font-mono text-sm font-semibold text-[#065f46]">
              {targetRange || '—'}
            </p>
          </div>
        </div>

        <p className="text-base leading-relaxed text-[#3e434d]">{metric.description}</p>

        {metric.signal_reason && (
          <div className="rounded-xl border border-[#d0d5dd] bg-[#f8fafc] px-3 py-2 text-xs font-medium text-[#0b0c0e]">
            {metric.signal_reason}
          </div>
        )}

        {metric.senior_tip && (
          <div className="rounded-xl border border-[#1f2de6]/20 bg-[#eef2ff]/70 px-3 py-2 text-xs leading-relaxed text-[#0b0c0e]">
            <span className="font-bold text-[#1f2de6]">{ui.tipLabel} </span>
            {metric.senior_tip}
          </div>
        )}
      </div>

      <div className="relative z-10 space-y-2.5 pt-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className={`rounded-lg border px-3 py-1 font-mono text-sm font-semibold ${st.badge}`}>
            {metric.value_badge}
          </span>
          <div className="flex items-center gap-2">
            {metric.verified === true && (
              <span className="inline-flex items-center gap-1 rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-2 py-0.5 text-[11px] font-semibold text-[#065f46]">
                <CheckCircle2 className="h-3 w-3" />
                {metric.source_page ? `${ui.verified} · p.${metric.source_page}` : ui.verified}
              </span>
            )}
            {metric.verified === false && (
              <span className="inline-flex items-center gap-1 rounded-full border border-[#fde68a] bg-[#fffbeb] px-2 py-0.5 text-[11px] font-semibold text-[#92400e]">
                <AlertTriangle className="h-3 w-3" />
                {ui.checkPdf}
              </span>
            )}
            {hasEvidence && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setShowEvidence((v) => !v);
                }}
                aria-expanded={showEvidence}
                className="inline-flex items-center gap-1 rounded-lg border border-[#d0d5dd] bg-[#eef0f3] px-2.5 py-1 text-[11px] font-semibold text-[#0b0c0e] transition-colors hover:border-[#1f2de6] hover:text-[#1f2de6]"
              >
                <FileText className="h-3 w-3" />
                {ui.evidence}
                {showEvidence ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
              </button>
            )}
          </div>
        </div>

        {showEvidence && (
          <div
            onClick={(e) => e.stopPropagation()}
            className="space-y-1.5 rounded-xl border border-[#d0d5dd] bg-[#eef0f3] p-3 text-xs text-[#3e434d]"
          >
            {metric.source_snippet ? (
              <div className="space-y-2">
                <span className="font-semibold text-[#1f2de6]">
                  {ui.pdfQuote}
                  {metric.source_page ? ` (${ui.pageLabel} ${metric.source_page})` : ''}:
                </span>
                <p className="mt-0.5 font-mono text-[11px] leading-relaxed text-[#0b0c0e]">
                  “{metric.source_snippet}”
                </p>
                {onInspectSource && (
                  <button
                    type="button"
                    onClick={() => onInspectSource(metric.source_page ?? 1, metric.source_snippet ?? null)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#1f2de6]/30 bg-white px-2.5 py-1 text-[11px] font-bold text-[#1f2de6] hover:bg-[#eef2ff]"
                  >
                    <FileText className="h-3 w-3" />
                    {language === 'hi' ? 'मूल पृष्ठ खोलें' : 'Open Source Page'}
                  </button>
                )}
              </div>
            ) : (
              <p className="font-medium text-[#92400e]">{ui.unverifiedNote}</p>
            )}
          </div>
        )}
      </div>
    </motion.div>
  );
}
