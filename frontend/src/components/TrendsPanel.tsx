import { ArrowDownRight, ArrowRight, ArrowUpRight, FolderOpen, TrendingUp } from 'lucide-react';
import type { BiomarkerTrendSeries, Language } from '../types/medilo';

interface TrendsPanelProps {
  series: BiomarkerTrendSeries[];
  reportCount: number;
  loading: boolean;
  error: string | null;
  language: Language;
  onOpenReport: (reportId: string) => void;
}

function statusHex(status: string): string {
  const s = (status || '').toLowerCase();
  if (s === 'red') return '#dc2626';
  if (s === 'yellow' || s === 'orange') return '#d97706';
  return '#059669';
}

function TrendSparkChart({
  item,
  isHi,
  onOpenReport,
}: {
  item: BiomarkerTrendSeries;
  isHi: boolean;
  onOpenReport: (reportId: string) => void;
}) {
  const width = 320;
  const height = 104;
  const padX = 18;
  const padY = 16;

  const vals = item.points.map((p) => p.value);
  if (item.normalMin != null) vals.push(item.normalMin);
  if (item.normalMax != null) vals.push(item.normalMax);

  const rawMin = Math.min(...vals);
  const rawMax = Math.max(...vals);
  const span = Math.max(1e-3, rawMax - rawMin);
  const minY = rawMin - span * 0.15;
  const maxY = rawMax + span * 0.15;

  const toY = (v: number) =>
    height - padY - ((v - minY) / Math.max(1e-3, maxY - minY)) * (height - padY * 2);
  const toX = (idx: number, total: number) =>
    total <= 1 ? width / 2 : padX + (idx / (total - 1)) * (width - padX * 2);

  const coords = item.points.map((pt, idx) => ({
    ...pt,
    x: toX(idx, item.points.length),
    y: toY(pt.value),
  }));

  const polyPoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');

  const bandTop =
    item.normalMax != null ? toY(item.normalMax) : item.normalMin != null ? padY : null;
  const bandBottom =
    item.normalMin != null ? toY(item.normalMin) : item.normalMax != null ? height - padY : null;

  const deltaLabel =
    item.latestDelta !== null && item.latestDelta !== undefined
      ? `${item.latestDelta > 0 ? '+' : ''}${item.latestDelta} ${item.unit}`.trim()
      : null;

  return (
    <div className="observatory-card space-y-3 rounded-2xl bg-white p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate font-display text-base font-bold text-[#0b0c0e]">{item.marker}</h3>
          <p className="text-xs text-[#5d6470]">
            {item.normalRange
              ? `${isHi ? 'सामान्य सीमा:' : 'Normal:'} ${item.normalRange}`
              : `${item.points.length} ${isHi ? 'रीडिंग' : 'readings'}`}
          </p>
        </div>

        <div className="text-right">
          <span
            className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-mono text-xs font-bold text-white"
            style={{ backgroundColor: statusHex(item.latestStatus) }}
          >
            {item.latestBadge}
          </span>
          {deltaLabel && (
            <p className="mt-1 inline-flex items-center justify-end gap-0.5 text-[11px] font-semibold text-[#5d6470]">
              {item.trendDirection === 'up' ? (
                <ArrowUpRight className="h-3.5 w-3.5 text-[#d97706]" />
              ) : item.trendDirection === 'down' ? (
                <ArrowDownRight className="h-3.5 w-3.5 text-[#059669]" />
              ) : (
                <ArrowRight className="h-3.5 w-3.5 text-[#5d6470]" />
              )}
              {deltaLabel}
            </p>
          )}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`${item.marker} trend chart`}
        className="w-full overflow-visible rounded-xl border border-[#e2e5ea] bg-[#f8fafc]"
      >
        {bandTop !== null && bandBottom !== null && bandBottom >= bandTop && (
          <rect
            x={padX}
            y={bandTop}
            width={width - padX * 2}
            height={Math.max(4, bandBottom - bandTop)}
            fill="#10b981"
            fillOpacity={0.14}
            rx={4}
          />
        )}
        {coords.length > 1 && (
          <polyline
            fill="none"
            stroke="#1f2de6"
            strokeWidth={2.5}
            strokeLinecap="round"
            strokeLinejoin="round"
            points={polyPoints}
          />
        )}
        {coords.map((pt, idx) => (
          <g key={`${pt.reportId}-${idx}`}>
            <circle
              cx={pt.x}
              cy={pt.y}
              r={5}
              fill={statusHex(pt.status)}
              stroke="#ffffff"
              strokeWidth={2}
            >
              <title>{`${pt.date}: ${pt.valueBadge}`}</title>
            </circle>
          </g>
        ))}
      </svg>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#5d6470]">
        <span>
          {item.points[0]?.date} → {item.points[item.points.length - 1]?.date}
        </span>
        <button
          type="button"
          onClick={() => onOpenReport(item.points[item.points.length - 1].reportId)}
          className="inline-flex items-center gap-1 font-semibold text-[#1f2de6] hover:underline"
        >
          <FolderOpen className="h-3 w-3" />
          {isHi ? 'नवीनतम रिपोर्ट खोलें' : 'Open latest report'}
        </button>
      </div>
    </div>
  );
}

export function TrendsPanel({
  series,
  reportCount,
  loading,
  error,
  language,
  onOpenReport,
}: TrendsPanelProps) {
  const isHi = language === 'hi';

  if (loading) {
    return (
      <p className="py-10 text-center text-sm font-medium text-[#5d6470]">
        {isHi ? 'बायोमार्कर ट्रेंड लोड हो रहे हैं...' : 'Loading biomarker trends...'}
      </p>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-[#dc2626]/30 bg-[#fef2f2] p-3 text-xs font-semibold text-[#991b1b]">
        {error}
      </div>
    );
  }

  if (series.length === 0) {
    return (
      <div className="observatory-card rounded-2xl bg-white p-8 text-center">
        <TrendingUp className="mx-auto h-8 w-8 text-[#1f2de6]/60" />
        <p className="mt-3 font-display text-base font-semibold text-[#0b0c0e]">
          {isHi ? 'ट्रेंड के लिए अभी कोई लैब डेटा नहीं है' : 'No lab biomarker trends yet'}
        </p>
        <p className="mt-1 text-xs text-[#5d6470]">
          {isHi
            ? 'समय के साथ बदलाव देखने के लिए कम से कम 2 लैब रिपोर्ट जोड़ें।'
            : 'Analyze 2 or more lab reports over time to track how your readings shift.'}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-[#d0d5dd] bg-white px-4 py-2.5 text-xs font-medium text-[#5d6470]">
        {isHi
          ? `${reportCount} लैब रिपोर्ट से ${series.length} बायोमार्कर ट्रैक किए गए (हरा क्षेत्र = सामान्य सीमा)।`
          : `Tracking ${series.length} biomarkers across ${reportCount} saved lab report${reportCount === 1 ? '' : 's'} (green band = normal range).`}
      </div>
      {series.map((item) => (
        <TrendSparkChart key={item.marker} item={item} isHi={isHi} onOpenReport={onOpenReport} />
      ))}
    </div>
  );
}
