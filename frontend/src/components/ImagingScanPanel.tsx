import { useRef, useState, type MouseEvent, type PointerEvent } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Contrast,
  HelpCircle,
  RotateCcw,
  RotateCw,
  Ruler,
  Scan,
  ShieldAlert,
  Sun,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import type { Language, ReportData } from '../types/medilo';

interface ImagingScanPanelProps {
  data: ReportData;
  language: Language;
}

interface Point {
  x: number;
  y: number;
}

export function ImagingScanPanel({ data, language }: ImagingScanPanelProps) {
  const [zoom, setZoom] = useState(1);
  const [contrast, setContrast] = useState(105);
  const [brightness, setBrightness] = useState(100);
  const [inverted, setInverted] = useState(false);
  const [rotation, setRotation] = useState(0);
  const [pan, setPan] = useState<Point>({ x: 0, y: 0 });
  const dragStartRef = useRef<{ clientX: number; clientY: number; panX: number; panY: number } | null>(null);

  const findings = data.imaging_findings;
  const slices = findings?.slices && findings.slices.length > 1 ? findings.slices : [];
  const [sliceIdx, setSliceIdx] = useState(() => (slices.length > 0 ? Math.floor(slices.length / 2) : 0));

  const [caliperMode, setCaliperMode] = useState(false);
  const [caliperPoints, setCaliperPoints] = useState<Point[]>([]);
  const [imgDims, setImgDims] = useState<{ w: number; h: number }>({ w: 0, h: 0 });
  const imgContainerRef = useRef<HTMLDivElement | null>(null);

  if (!findings) return null;

  const isHi = language === 'hi';
  const activePreviewUrl = slices.length > 0 ? slices[Math.min(sliceIdx, slices.length - 1)] : data.preview_data_url;

  const handleReset = () => {
    setZoom(1);
    setContrast(105);
    setBrightness(100);
    setInverted(false);
    setRotation(0);
    setPan({ x: 0, y: 0 });
    setCaliperPoints([]);
  };

  const handlePointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (caliperMode || zoom <= 1) return;
    dragStartRef.current = {
      clientX: e.clientX,
      clientY: e.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  };

  const handlePointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!dragStartRef.current) return;
    setPan({
      x: dragStartRef.current.panX + (e.clientX - dragStartRef.current.clientX),
      y: dragStartRef.current.panY + (e.clientY - dragStartRef.current.clientY),
    });
  };

  const handlePointerUp = () => {
    dragStartRef.current = null;
  };

  const handleCaliperClick = (e: MouseEvent<HTMLDivElement>) => {
    if (!caliperMode || !imgContainerRef.current) return;
    const rect = imgContainerRef.current.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / Math.max(1, rect.height)));
    setCaliperPoints((prev) => (prev.length >= 2 ? [{ x: nx, y: ny }] : [...prev, { x: nx, y: ny }]));
  };

  let caliperLabel: string | null = null;
  if (caliperPoints.length === 2) {
    const [p1, p2] = caliperPoints;
    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const pct = Math.sqrt(dx * dx + dy * dy) * 100;
    const spacing = findings.pixel_spacing;
    if (spacing && imgDims.w > 0 && imgDims.h > 0) {
      const mmX = dx * imgDims.w * spacing[1];
      const mmY = dy * imgDims.h * spacing[0];
      const mm = Math.sqrt(mmX * mmX + mmY * mmY);
      caliperLabel = `${mm.toFixed(1)} mm`;
    } else {
      caliperLabel = `${pct.toFixed(1)}% ${isHi ? 'फैलाव' : 'span'}`;
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-2xl font-bold text-[#0b0c0e]">
            {isHi ? 'मेडिकल इमेजिंग और अवलोकन' : 'Medical Imaging & Visual Observations'}
          </h2>
          <p className="text-sm text-[#5d6470]">
            {isHi
              ? 'ज़ूम, ब्राइटनेस, रोटेशन और स्लाइस स्क्रबर से स्कैन देखें — सटीक निदान के लिए रेडियोलॉजिस्ट की पुष्टि आवश्यक है।'
              : 'Inspect the uploaded scan with zoom, brightness, rotation, and slice controls — formal radiologist review is required.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#1f2de6]/30 bg-[#eef2ff] px-3 py-1 text-[#1f2de6]">
            <Scan className="h-3.5 w-3.5" />
            {findings.modality}
          </span>
          <span className="rounded-full border border-[#d0d5dd] bg-white px-3 py-1 text-[#0b0c0e]">
            {findings.body_part}
          </span>
          {slices.length > 1 && (
            <span className="rounded-full border border-[#a7f3d0] bg-[#ecfdf5] px-3 py-1 text-[#065f46]">
              {findings.slice_count || slices.length} {isHi ? 'स्लाइस' : 'slices'}
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Interactive Scan Viewer */}
        <div className="observatory-card space-y-3 rounded-2xl bg-white p-4 lg:col-span-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e2e5ea] pb-3">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setZoom((z) => {
                    const next = Math.max(1, Number((z - 0.25).toFixed(2)));
                    if (next === 1) setPan({ x: 0, y: 0 });
                    return next;
                  });
                }}
                aria-label="Zoom out"
                className="rounded-lg border border-[#d0d5dd] bg-[#eef0f3] p-1.5 text-[#0b0c0e] hover:border-[#1f2de6]"
              >
                <ZoomOut className="h-4 w-4" />
              </button>
              <span className="min-w-[44px] text-center font-mono text-xs font-bold text-[#0b0c0e]">
                {zoom.toFixed(2)}x
              </span>
              <button
                type="button"
                onClick={() => setZoom((z) => Math.min(3, Number((z + 0.25).toFixed(2))))}
                aria-label="Zoom in"
                className="rounded-lg border border-[#d0d5dd] bg-[#eef0f3] p-1.5 text-[#0b0c0e] hover:border-[#1f2de6]"
              >
                <ZoomIn className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex items-center gap-1 text-xs font-semibold text-[#5d6470]" title="Contrast">
                <Contrast className="h-3.5 w-3.5 text-[#1f2de6]" />
                <input
                  type="range"
                  min={70}
                  max={180}
                  value={contrast}
                  onChange={(e) => setContrast(Number(e.target.value))}
                  aria-label="Scan contrast"
                  className="w-16 accent-[#1f2de6]"
                />
              </label>

              <label className="inline-flex items-center gap-1 text-xs font-semibold text-[#5d6470]" title="Brightness">
                <Sun className="h-3.5 w-3.5 text-[#1f2de6]" />
                <input
                  type="range"
                  min={60}
                  max={180}
                  value={brightness}
                  onChange={(e) => setBrightness(Number(e.target.value))}
                  aria-label="Scan brightness"
                  className="w-16 accent-[#1f2de6]"
                />
              </label>

              <button
                type="button"
                onClick={() => setRotation((r) => (r + 90) % 360)}
                aria-label="Rotate 90 degrees"
                title={isHi ? '90° घुमाएँ' : 'Rotate 90°'}
                className="rounded-lg border border-[#d0d5dd] bg-[#eef0f3] p-1.5 text-[#0b0c0e] hover:border-[#1f2de6]"
              >
                <RotateCw className="h-3.5 w-3.5" />
              </button>

              <button
                type="button"
                onClick={() => setInverted((v) => !v)}
                className={`rounded-lg border px-2 py-1 text-xs font-semibold transition-colors ${
                  inverted
                    ? 'border-[#1f2de6] bg-[#1f2de6] text-white'
                    : 'border-[#d0d5dd] bg-[#eef0f3] text-[#0b0c0e]'
                }`}
              >
                {isHi ? 'इन्वर्ट' : 'Invert'}
              </button>

              <button
                type="button"
                onClick={() => {
                  setCaliperMode((m) => !m);
                  setCaliperPoints([]);
                }}
                aria-pressed={caliperMode}
                title={isHi ? 'दूरी मापने के लिए 2 बिंदु चुनें' : 'Click 2 points to measure'}
                className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-semibold transition-colors ${
                  caliperMode
                    ? 'border-[#1f2de6] bg-[#1f2de6] text-white'
                    : 'border-[#d0d5dd] bg-[#eef0f3] text-[#0b0c0e]'
                }`}
              >
                <Ruler className="h-3.5 w-3.5" />
                {isHi ? 'माप' : 'Measure'}
              </button>

              <button
                type="button"
                onClick={handleReset}
                aria-label="Reset scan view"
                className="rounded-lg border border-[#d0d5dd] bg-[#eef0f3] p-1.5 text-[#5d6470] hover:text-[#0b0c0e]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div
            ref={imgContainerRef}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerLeave={handlePointerUp}
            onClick={handleCaliperClick}
            className={`relative flex max-h-[420px] min-h-[280px] select-none items-center justify-center overflow-hidden rounded-xl bg-[#0b0c0e] p-3 ${
              caliperMode ? 'cursor-crosshair' : zoom > 1 ? 'cursor-grab active:cursor-grabbing' : ''
            }`}
          >
            {activePreviewUrl ? (
              <img
                src={activePreviewUrl}
                alt={`${findings.modality} ${findings.body_part}`}
                draggable={false}
                onLoad={(e) =>
                  setImgDims({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })
                }
                className="max-h-[380px] rounded-lg object-contain transition-transform duration-150"
                style={{
                  transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom}) rotate(${rotation}deg)`,
                  filter: `brightness(${brightness}%) contrast(${contrast}%) ${inverted ? 'invert(1)' : ''}`,
                }}
              />
            ) : (
              <p className="text-sm text-[#8e8f92]">
                {isHi ? 'स्कैन प्रीव्यू उपलब्ध नहीं है।' : 'Scan preview unavailable.'}
              </p>
            )}

            {caliperPoints.length > 0 && (
              <svg
                viewBox="0 0 100 100"
                preserveAspectRatio="none"
                className="pointer-events-none absolute inset-0 h-full w-full"
              >
                {caliperPoints.length === 2 && (
                  <line
                    x1={caliperPoints[0].x * 100}
                    y1={caliperPoints[0].y * 100}
                    x2={caliperPoints[1].x * 100}
                    y2={caliperPoints[1].y * 100}
                    stroke="#38bdf8"
                    strokeWidth={0.75}
                    strokeDasharray="1.5 1"
                  />
                )}
                {caliperPoints.map((pt, idx) => (
                  <circle key={idx} cx={pt.x * 100} cy={pt.y * 100} r={1.4} fill="#38bdf8" />
                ))}
              </svg>
            )}

            {caliperLabel && (
              <span className="pointer-events-none absolute bottom-3 right-3 rounded-lg bg-[#0b0c0e]/85 px-2.5 py-1 font-mono text-xs font-bold text-[#38bdf8]">
                {caliperLabel}
              </span>
            )}
          </div>

          {slices.length > 1 && (
            <div className="flex items-center gap-2 rounded-xl border border-[#e2e5ea] bg-[#f8fafc] px-3 py-2">
              <button
                type="button"
                onClick={() => setSliceIdx((s) => Math.max(0, s - 1))}
                aria-label="Previous slice"
                className="rounded-lg border border-[#d0d5dd] bg-white p-1 text-[#0b0c0e] hover:border-[#1f2de6]"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <input
                type="range"
                min={0}
                max={slices.length - 1}
                value={sliceIdx}
                onChange={(e) => setSliceIdx(Number(e.target.value))}
                aria-label="DICOM slice scrubber"
                className="flex-1 accent-[#1f2de6]"
              />
              <button
                type="button"
                onClick={() => setSliceIdx((s) => Math.min(slices.length - 1, s + 1))}
                aria-label="Next slice"
                className="rounded-lg border border-[#d0d5dd] bg-white p-1 text-[#0b0c0e] hover:border-[#1f2de6]"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
              <span className="min-w-[72px] text-right font-mono text-xs font-bold text-[#0b0c0e]">
                {sliceIdx + 1} / {slices.length}
              </span>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#5d6470]">
            <p>
              <span className="font-semibold text-[#0b0c0e]">
                {isHi ? 'इमेज गुणवत्ता:' : 'Scan quality:'}{' '}
              </span>
              {findings.scan_quality}
            </p>
            {caliperMode && (
              <span className="font-semibold text-[#1f2de6]">
                {isHi ? 'मापने के लिए इमेज पर 2 बिंदु क्लिक करें' : 'Click 2 points on scan to measure'}
              </span>
            )}
          </div>
        </div>

        {/* Observations & Doctor Questions */}
        <div className="space-y-4 lg:col-span-6">
          <div className="observatory-card space-y-3 rounded-2xl bg-white p-5">
            <h3 className="font-display text-lg font-semibold text-[#0b0c0e]">
              {isHi ? 'स्कैन में दिखने वाले मुख्य बिंदु' : 'Key Visual Observations'}
            </h3>
            <ul className="space-y-2.5 text-sm leading-relaxed text-[#3e434d]">
              {findings.observations.map((obs, i) => (
                <li
                  key={i}
                  className="flex items-start gap-2.5 rounded-xl border border-[#e2e5ea] bg-[#f8fafc] p-3"
                >
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#1f2de6] text-[11px] font-bold text-white">
                    {i + 1}
                  </span>
                  <span>{obs}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="observatory-card space-y-3 rounded-2xl bg-white p-5">
            <div className="flex items-center gap-2 text-[#1f2de6]">
              <HelpCircle className="h-5 w-5" />
              <h3 className="font-display text-lg font-semibold text-[#0b0c0e]">
                {isHi ? 'अपने डॉक्टर / रेडियोलॉजिस्ट से पूछें' : 'Questions for Your Doctor'}
              </h3>
            </div>
            <ul className="space-y-2 text-sm text-[#3e434d]">
              {findings.questions_for_doctor.map((q, i) => (
                <li
                  key={i}
                  className="rounded-xl border border-[#1f2de6]/20 bg-[#eef2ff]/60 px-3.5 py-2.5 font-medium text-[#0b0c0e]"
                >
                  {q}
                </li>
              ))}
            </ul>
          </div>

          {findings.safety_note && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-[#fde68a] bg-[#fffbeb] p-4 text-xs leading-relaxed text-[#92400e]">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#d97706]" />
              <p className="font-medium">{findings.safety_note}</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
