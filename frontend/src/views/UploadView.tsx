import { useEffect, useRef, useState, type DragEvent } from 'react';
import { motion } from 'framer-motion';
import gsap from 'gsap';
import {
  Activity,
  ArrowRight,
  FileText,
  Languages,
  ShieldCheck,
  UploadCloud,
  Volume2,
} from 'lucide-react';
import { MagneticButton } from '../components/MagneticButton';
import type { Language } from '../types/medilo';

interface UploadViewProps {
  language: Language;
  onLanguageChange: (lang: Language) => void;
  onUpload: (file: File, language: Language) => Promise<void>;
  onPulse: () => void;
  isUploading: boolean;
  error: string | null;
}

const MAX_BYTES = 16 * 1024 * 1024;

export function UploadView({
  language,
  onLanguageChange,
  onUpload,
  onPulse,
  isUploading,
  error,
}: UploadViewProps) {
  const rootRef = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    const ctx = gsap.context(() => {
      gsap.from('[data-hero-stagger]', {
        y: 26,
        opacity: 0,
        duration: 0.72,
        stagger: 0.09,
        ease: 'power3.out',
        clearProps: 'transform',
      });
    }, rootRef);
    return () => ctx.revert();
  }, []);

  const validateAndSetFile = (file: File | undefined) => {
    setLocalError(null);
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setLocalError('Please select a PDF medical report (.pdf).');
      return;
    }
    if (file.size > MAX_BYTES) {
      setLocalError('This PDF exceeds the 16 MB upload limit.');
      return;
    }
    setSelectedFile(file);
    onPulse();
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    validateAndSetFile(e.dataTransfer.files?.[0]);
  };

  const handleSubmit = async () => {
    if (!selectedFile || isUploading) return;
    onPulse();
    await onUpload(selectedFile, language);
  };

  const activeError = localError || error;

  return (
    <motion.section
      ref={rootRef}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, y: -16 }}
      transition={{ duration: 0.35 }}
      className="mx-auto grid max-w-6xl grid-cols-1 items-center gap-10 lg:grid-cols-12"
    >
      <div className="space-y-8 lg:col-span-7">
        <div className="space-y-4">
          <h1
            data-hero-stagger
            className="font-display text-4xl font-bold leading-[1.06] text-[#F8FAFC] sm:text-5xl lg:text-6xl"
          >
            Understand every lab report in plain, spoken clarity.
          </h1>
          <p
            data-hero-stagger
            className="max-w-[60ch] text-lg leading-relaxed text-[#94A3B8]"
          >
            Drop any diagnostic PDF. Medilo maps your biomarkers, explains each measurement in
            human terms, and narrates your health summary in warm English or Hindi.
          </p>
        </div>

        {/* Language Toggle */}
        <div data-hero-stagger className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-2 text-sm font-medium text-[#94A3B8]">
            <Languages className="h-4 w-4 text-[#2DD4BF]" />
            Voice &amp; Summary Language
          </span>
          <div
            role="radiogroup"
            aria-label="Report language"
            className="inline-flex rounded-xl border border-slate-700/70 bg-slate-900/80 p-1"
          >
            {(['en', 'hi'] as const).map((lang) => {
              const active = language === lang;
              return (
                <button
                  key={lang}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => {
                    onLanguageChange(lang);
                    onPulse();
                  }}
                  className={`min-h-[44px] rounded-lg px-4 text-sm font-semibold transition-all ${
                    active
                      ? 'bg-[#2DD4BF] text-[#05080F] shadow-sm'
                      : 'text-[#94A3B8] hover:text-[#F8FAFC]'
                  }`}
                >
                  {lang === 'en' ? 'English' : 'हिन्दी (Hindi)'}
                </button>
              );
            })}
          </div>
        </div>

        {/* Magnetic Dropzone Card */}
        <div
          data-hero-stagger
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              inputRef.current?.click();
            }
          }}
          role="button"
          tabIndex={0}
          aria-label="Upload medical report PDF"
          className={`observatory-card group relative cursor-pointer overflow-hidden rounded-2xl p-6 sm:p-8 transition-transform duration-300 ${
            dragActive
              ? 'scale-[1.015] border-[#2DD4BF] bg-[#2DD4BF]/10'
              : 'hover:-translate-y-1'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,application/pdf"
            className="hidden"
            onChange={(e) => validateAndSetFile(e.target.files?.[0])}
          />

          <div className="flex flex-col items-start gap-5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-4">
              <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-[#2DD4BF]/35 bg-[#2DD4BF]/10 text-[#2DD4BF] transition-transform duration-300 group-hover:scale-110">
                {selectedFile ? (
                  <FileText className="h-7 w-7" />
                ) : (
                  <UploadCloud className="h-7 w-7" />
                )}
              </div>
              <div>
                <p className="font-display text-lg font-semibold text-[#F8FAFC]">
                  {selectedFile ? selectedFile.name : 'Drop your medical PDF here'}
                </p>
                <p className="text-sm text-[#94A3B8]">
                  {selectedFile
                    ? `${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB · Ready for analysis`
                    : 'Or click to browse from your device · PDF up to 16 MB'}
                </p>
              </div>
            </div>

            <span className="rounded-lg border border-slate-700/80 bg-slate-800/80 px-3.5 py-2 text-xs font-semibold text-[#CBD5E1]">
              {selectedFile ? 'Change PDF' : 'Select File'}
            </span>
          </div>
        </div>

        {activeError && (
          <div
            role="alert"
            className="rounded-xl border border-[#FB7185]/40 bg-[#FB7185]/10 px-4 py-3 text-sm font-medium text-[#FECDD3]"
          >
            {activeError}
          </div>
        )}

        {/* Primary Magnetic CTA + Telemetry */}
        <div
          data-hero-stagger
          className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between"
        >
          <MagneticButton
            type="button"
            disabled={!selectedFile || isUploading}
            onClick={handleSubmit}
            className="inline-flex min-h-[56px] items-center justify-center rounded-xl bg-[#2DD4BF] px-8 py-3.5 font-display text-base font-bold text-[#05080F] shadow-xl shadow-[#2DD4BF]/20 transition-colors hover:bg-[#5EEAD4] disabled:cursor-not-allowed disabled:opacity-40"
          >
            {isUploading ? 'Uploading Report...' : 'Analyze Report'}
            <ArrowRight className="h-5 w-5" />
          </MagneticButton>

          <div className="flex flex-wrap items-center gap-5 text-sm text-[#94A3B8]">
            <span className="inline-flex items-center gap-2">
              <Activity className="h-4 w-4 text-[#2DD4BF]" />
              Hybrid AI + Qwen
            </span>
            <span className="inline-flex items-center gap-2">
              <Volume2 className="h-4 w-4 text-[#2DD4BF]" />
              Murf AI Voice
            </span>
            <span className="inline-flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#2DD4BF]" />
              Rate-Safe Cache
            </span>
          </div>
        </div>
      </div>

      <div className="hidden lg:col-span-5 lg:block" />
    </motion.section>
  );
}
