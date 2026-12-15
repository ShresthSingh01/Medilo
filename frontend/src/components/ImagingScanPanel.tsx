import { useState } from 'react';
import { Contrast, HelpCircle, RotateCcw, Scan, ShieldAlert, ZoomIn, ZoomOut } from 'lucide-react';
import type { Language, ReportData } from '../types/medilo';

interface ImagingScanPanelProps {
  data: ReportData;
  language: Language;
}

export function ImagingScanPanel({ data, language }: ImagingScanPanelProps) {
  const [zoom, setZoom] = useState(1);
  const [contrast, setContrast] = useState(105);
  const [inverted, setInverted] = useState(false);

  const findings = data.imaging_findings;
  if (!findings) return null;

  const isHi = language === 'hi';

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-2xl font-bold text-[#0b0c0e]">
            {isHi ? 'मेडिकल इमेजिंग और अवलोकन' : 'Medical Imaging & Visual Observations'}
          </h2>
          <p className="text-sm text-[#5d6470]">
            {isHi
              ? 'ज़ूम और कंट्रास्ट से स्कैन देखें — सटीक निदान के लिए रेडियोलॉजिस्ट की पुष्टि आवश्यक है।'
              : 'Inspect the uploaded scan with zoom and contrast — formal radiologist review is required.'}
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
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Interactive Scan Viewer */}
        <div className="observatory-card space-y-3 rounded-2xl bg-white p-4 lg:col-span-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e2e5ea] pb-3">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setZoom((z) => Math.max(1, Number((z - 0.25).toFixed(2))))}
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
                onClick={() => setZoom((z) => Math.min(2.5, Number((z + 0.25).toFixed(2))))}
                aria-label="Zoom in"
                className="rounded-lg border border-[#d0d5dd] bg-[#eef0f3] p-1.5 text-[#0b0c0e] hover:border-[#1f2de6]"
              >
                <ZoomIn className="h-4 w-4" />
              </button>
            </div>

            <div className="flex items-center gap-2">
              <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#5d6470]">
                <Contrast className="h-3.5 w-3.5 text-[#1f2de6]" />
                <input
                  type="range"
                  min={70}
                  max={180}
                  value={contrast}
                  onChange={(e) => setContrast(Number(e.target.value))}
                  aria-label="Scan contrast"
                  className="w-20 accent-[#1f2de6]"
                />
              </label>

              <button
                type="button"
                onClick={() => setInverted((v) => !v)}
                className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition-colors ${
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
                  setZoom(1);
                  setContrast(105);
                  setInverted(false);
                }}
                aria-label="Reset scan view"
                className="rounded-lg border border-[#d0d5dd] bg-[#eef0f3] p-1.5 text-[#5d6470] hover:text-[#0b0c0e]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="flex max-h-[420px] min-h-[280px] items-center justify-center overflow-auto rounded-xl bg-[#0b0c0e] p-3">
            {data.preview_data_url ? (
              <img
                src={data.preview_data_url}
                alt={`${findings.modality} ${findings.body_part}`}
                className="max-h-[380px] rounded-lg object-contain transition-transform duration-150"
                style={{
                  transform: `scale(${zoom})`,
                  filter: `contrast(${contrast}%) ${inverted ? 'invert(1)' : ''}`,
                }}
              />
            ) : (
              <p className="text-sm text-[#8e8f92]">
                {isHi ? 'स्कैन प्रीव्यू उपलब्ध नहीं है।' : 'Scan preview unavailable.'}
              </p>
            )}
          </div>
          <p className="text-xs text-[#5d6470]">
            <span className="font-semibold text-[#0b0c0e]">
              {isHi ? 'इमेज गुणवत्ता:' : 'Scan quality:'}{' '}
            </span>
            {findings.scan_quality}
          </p>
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
