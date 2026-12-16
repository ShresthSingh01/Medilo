import { useEffect, useRef, useState, type DragEvent } from 'react';
import { motion } from 'framer-motion';
import gsap from 'gsap';
import {
  ArrowRight,
  FileText,
  Languages,
  Lock,
  Move3d,
  PlayCircle,
  ShieldCheck,
  Sparkles,
  UploadCloud,
  Volume2,
} from 'lucide-react';
import { generateVoice } from '../api/medilo';
import { MagneticButton } from '../components/MagneticButton';
import { getUiStrings } from '../i18n/translations';
import { LANGUAGE_META, type Language } from '../types/medilo';

interface UploadViewProps {
  language: Language;
  onLanguageChange: (lang: Language) => void;
  onUpload: (
    file: File,
    language: Language,
    options?: { redactPii?: boolean; localOnly?: boolean }
  ) => Promise<void>;
  onLoadDemo: (language: Language) => Promise<void>;
  onPulse: () => void;
  isUploading: boolean;
  isLoadingDemo: boolean;
  error: string | null;
  audio?: {
    isPlaying: boolean;
    activeSourceId: string | null;
    unlockAudio?: () => void;
    playAudio: (
      url: string | null | undefined,
      sourceId: string,
      fallbackText?: string,
      lang?: Language
    ) => void;
    stop: () => void;
  };
}

const MAX_BYTES = 16 * 1024 * 1024;

const AVATAR_GREETINGS: Record<Language, string> = {
  en: 'Hello! I am Medilo, your clinical companion. Upload a lab PDF and I will explain every number calmly.',
  hi: 'नमस्ते! मैं मेडिलो हूँ। अपनी लैब रिपोर्ट PDF अपलोड करें, मैं हर नंबर को सरल भाषा में समझाऊँगा।',
  ta: 'வணக்கம்! நான் மெடிலோ. உங்கள் மருத்துவ அறிக்கையைப் பதிவேற்றுங்கள், எளிமையாக விளக்குகிறேன்.',
  mr: 'नमस्कार! मी मेडिलो आहे. तुमची लॅब रिपोर्ट PDF अपलोड करा, मी प्रत्येक आकडा सोप्या भाषेत समजावून सांगेन.',
};

export function UploadView({
  language,
  onLanguageChange,
  onUpload,
  onLoadDemo,
  onPulse,
  isUploading,
  isLoadingDemo,
  error,
  audio,
}: UploadViewProps) {
  const rootRef = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [greetingLoading, setGreetingLoading] = useState(false);
  const [redactPii, setRedactPii] = useState(false);
  const [localOnly, setLocalOnly] = useState(false);
  const ui = getUiStrings(language);

  useEffect(() => {
    if (typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      return;
    }
    const ctx = gsap.context(() => {
      gsap.from('[data-enter]', {
        y: 20,
        opacity: 0,
        duration: 0.62,
        stagger: 0.07,
        ease: 'power3.out',
        clearProps: 'transform',
      });
    }, rootRef);
    return () => ctx.revert();
  }, []);

  const validateAndSetFile = (file: File | undefined) => {
    setLocalError(null);
    if (!file) return;
    if (!/\.(pdf|png|jpe?g|webp|dcm)$/i.test(file.name)) {
      setLocalError(ui.invalidPdfError);
      return;
    }
    if (file.size > MAX_BYTES) {
      setLocalError(ui.fileTooLargeError);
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
    await onUpload(selectedFile, language, { redactPii, localOnly });
  };

  const activeError = localError || error;

  return (
    <motion.section
      ref={rootRef}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0, y: -14 }}
      transition={{ duration: 0.35 }}
      className="mx-auto max-w-6xl space-y-20 pb-14"
    >
      {/* Above-the-Fold Precision Instrument Hero */}
      <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-10">
        <div className="space-y-6 lg:col-span-7">
          <div className="space-y-3">
            <h1
              data-enter
              className="font-display text-4xl font-semibold leading-[1.03] tracking-[-0.04em] text-[#0b0c0e] sm:text-5xl lg:text-[54px]"
            >
              {ui.heroTitle}
            </h1>
            <p
              data-enter
              className="max-w-[58ch] text-lg leading-relaxed text-[#3e434d]"
            >
              {ui.heroSubtitle}
            </p>
          </div>

          {/* Language Selector */}
          <div data-enter className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-2 text-sm font-semibold text-[#3e434d]">
              <Languages className="h-4 w-4 text-[#1f2de6]" />
              {ui.languageLabel}
            </span>
            <div
              role="radiogroup"
              aria-label="Report language"
              className="inline-flex flex-wrap gap-1 rounded-xl border border-[#d0d5dd] bg-white p-1 shadow-sm"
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
                    className={`min-h-[42px] rounded-lg px-3.5 text-sm font-semibold transition-all ${
                      active
                        ? 'bg-[#1f2de6] text-white shadow-sm'
                        : 'text-[#3e434d] hover:bg-[#eef0f3] hover:text-[#0b0c0e]'
                    }`}
                  >
                    {LANGUAGE_META[lang].nativeLabel}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Precision Dropzone Card with Immediate Inline Analyze CTA */}
          <div
            data-enter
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
            className={`observatory-card group relative cursor-pointer overflow-hidden rounded-2xl p-5 sm:p-6 ${
              dragActive
                ? 'border-[#1f2de6] bg-[#eef2ff]'
                : selectedFile
                  ? 'border-[#1f2de6] bg-white'
                  : ''
            }`}
          >
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,.dcm,application/pdf,image/png,image/jpeg,image/webp,application/dicom"
              className="hidden"
              onChange={(e) => validateAndSetFile(e.target.files?.[0])}
            />

            <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-4">
                <div className="flex h-13 w-13 shrink-0 items-center justify-center rounded-2xl border border-[#1f2de6]/25 bg-[#eef2ff] text-[#1f2de6] transition-transform duration-200 group-hover:scale-105">
                  {selectedFile ? (
                    <FileText className="h-6 w-6" />
                  ) : (
                    <UploadCloud className="h-6 w-6" />
                  )}
                </div>
                <div className="min-w-0">
                  <p className="truncate font-display text-lg font-semibold text-[#0b0c0e]">
                    {selectedFile ? selectedFile.name : ui.dropTitle}
                  </p>
                  <p className="text-sm text-[#5d6470]">
                    {selectedFile
                      ? `${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB · Ready to analyze`
                      : ui.dropSubtitle}
                  </p>
                </div>
              </div>

              <div className="flex shrink-0 flex-wrap items-center gap-2">
                {selectedFile && (
                  <button
                    type="button"
                    disabled={isUploading || isLoadingDemo}
                    onClick={(e) => {
                      e.stopPropagation();
                      handleSubmit();
                    }}
                    className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-[#1f2de6] px-4 py-2 font-display text-sm font-semibold text-white shadow-md shadow-[#1f2de6]/25 transition-all hover:-translate-y-0.5 hover:bg-[#1723bd] active:translate-y-0 disabled:opacity-50"
                  >
                    {isUploading ? ui.uploadingReport : ui.analyzeReport}
                    <ArrowRight className="h-4 w-4" />
                  </button>
                )}
                <span className="rounded-xl border border-[#d0d5dd] bg-[#eef0f3] px-3.5 py-2.5 text-xs font-semibold text-[#0b0c0e]">
                  {selectedFile ? ui.changePdf : ui.selectFile}
                </span>
              </div>
            </div>
          </div>

          {/* Privacy & Processing Controls */}
          <div data-enter className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <button
              type="button"
              role="switch"
              aria-checked={redactPii}
              onClick={() => setRedactPii((v) => !v)}
              className={`flex min-h-[48px] items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left transition-all ${
                redactPii
                  ? 'border-[#1f2de6] bg-[#eef2ff] text-[#0b0c0e]'
                  : 'border-[#d0d5dd] bg-white text-[#3e434d] hover:border-[#1f2de6]/50'
              }`}
            >
              <span className="flex items-center gap-2.5">
                <ShieldCheck className={`h-4 w-4 shrink-0 ${redactPii ? 'text-[#1f2de6]' : 'text-[#5d6470]'}`} />
                <span>
                  <span className="block text-xs font-bold text-[#0b0c0e]">
                    {language === 'hi' ? 'व्यक्तिगत जानकारी छिपाएँ (PII)' : 'Mask Personal Info (PII)'}
                  </span>
                  <span className="block text-[11px] text-[#5d6470]">
                    {language === 'hi' ? 'नाम, फोन, ID क्लाउड से पहले हटाएँ' : 'Strip name, phone & IDs before AI'}
                  </span>
                </span>
              </span>
              <span
                className={`h-5 w-9 shrink-0 rounded-full p-0.5 transition-colors ${
                  redactPii ? 'bg-[#1f2de6]' : 'bg-[#d0d5dd]'
                }`}
              >
                <span
                  className={`block h-4 w-4 rounded-full bg-white transition-transform ${
                    redactPii ? 'translate-x-4' : 'translate-x-0'
                  }`}
                />
              </span>
            </button>

            <button
              type="button"
              role="switch"
              aria-checked={localOnly}
              onClick={() => setLocalOnly((v) => !v)}
              className={`flex min-h-[48px] items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left transition-all ${
                localOnly
                  ? 'border-[#059669] bg-[#ecfdf5] text-[#0b0c0e]'
                  : 'border-[#d0d5dd] bg-white text-[#3e434d] hover:border-[#059669]/50'
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Lock className={`h-4 w-4 shrink-0 ${localOnly ? 'text-[#059669]' : 'text-[#5d6470]'}`} />
                <span>
                  <span className="block text-xs font-bold text-[#0b0c0e]">
                    {language === 'hi' ? 'केवल लोकल मोड' : 'Local-Only Mode'}
                  </span>
                  <span className="block text-[11px] text-[#5d6470]">
                    {language === 'hi' ? 'बिना क्लाउड AI के ऑफ़लाइन विश्लेषण' : 'Zero cloud AI or cloud voice calls'}
                  </span>
                </span>
              </span>
              <span
                className={`h-5 w-9 shrink-0 rounded-full p-0.5 transition-colors ${
                  localOnly ? 'bg-[#059669]' : 'bg-[#d0d5dd]'
                }`}
              >
                <span
                  className={`block h-4 w-4 rounded-full bg-white transition-transform ${
                    localOnly ? 'translate-x-4' : 'translate-x-0'
                  }`}
                />
              </span>
            </button>
          </div>

          {activeError && (
            <div
              role="alert"
              className="rounded-xl border border-[#dc2626]/35 bg-[#fef2f2] px-4 py-3 text-sm font-semibold text-[#991b1b]"
            >
              {activeError}
            </div>
          )}

          {/* Primary Actions */}
          <div data-enter className="space-y-4">
            <div className="flex flex-wrap items-center gap-3.5">
              <MagneticButton
                type="button"
                disabled={!selectedFile || isUploading || isLoadingDemo}
                onClick={handleSubmit}
                className="inline-flex min-h-[52px] items-center justify-center rounded-xl bg-[#1f2de6] px-7 py-3 font-display text-base font-semibold text-white shadow-lg shadow-[#1f2de6]/20 transition-all hover:-translate-y-0.5 hover:bg-[#1723bd] active:translate-y-0 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {isUploading ? ui.uploadingReport : ui.analyzeReport}
                <ArrowRight className="h-5 w-5" />
              </MagneticButton>

              <button
                type="button"
                disabled={isUploading || isLoadingDemo}
                onClick={() => {
                  onPulse();
                  onLoadDemo(language);
                }}
                className="inline-flex min-h-[52px] items-center justify-center gap-2.5 rounded-xl border border-[#d0d5dd] bg-white px-6 py-3 font-display text-base font-semibold text-[#0b0c0e] shadow-sm transition-all hover:-translate-y-0.5 hover:border-[#1f2de6] hover:text-[#1f2de6] active:translate-y-0 disabled:opacity-45"
              >
                <PlayCircle className="h-5 w-5 text-[#1f2de6]" />
                {isLoadingDemo ? ui.loadingSample : ui.trySample}
              </button>
            </div>
          </div>
        </div>

        {/* Right Column: Ceramic & Cobalt 3D Companion HUD */}
        <div
          data-enter
          className="pointer-events-none flex flex-col justify-between gap-4 lg:col-span-5 lg:min-h-[490px]"
        >
          <div className="flex items-center justify-end">
            <span className="inline-flex items-center gap-2 rounded-full border border-[#d0d5dd] bg-white px-3.5 py-1.5 text-xs font-semibold text-[#0b0c0e] shadow-sm">
              <Move3d className="h-4 w-4 text-[#1f2de6]" />
              {ui.dragOrbit}
            </span>
          </div>

          <div className="observatory-card pointer-events-auto mt-auto space-y-3 rounded-2xl p-4">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#eef2ff] text-[#1f2de6]">
                <Sparkles className="h-4 w-4" />
              </span>
              <div className="flex-1 space-y-2">
                <p className="text-sm font-medium leading-relaxed text-[#0b0c0e]">
                  {selectedFile
                    ? `${ui.readyToScanPrefix} "${selectedFile.name}". ${ui.readyToScanSuffix}`
                    : AVATAR_GREETINGS[language]}
                </p>
                {audio && (
                  <button
                    type="button"
                    disabled={greetingLoading}
                    onClick={async () => {
                      audio.unlockAudio?.();
                      if (audio.isPlaying && audio.activeSourceId === 'hero-greeting') {
                        audio.stop();
                        return;
                      }
                      const text = AVATAR_GREETINGS[language];
                      setGreetingLoading(true);
                      try {
                        const res = await generateVoice(text, language);
                        audio.playAudio(res.audioUrl, 'hero-greeting', text, language);
                      } catch {
                        audio.playAudio(null, 'hero-greeting', text, language);
                      } finally {
                        setGreetingLoading(false);
                      }
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#1f2de6]/30 bg-[#eef2ff] px-3 py-1.5 text-xs font-semibold text-[#1f2de6] transition-colors hover:bg-[#dfe6ff] disabled:opacity-50"
                  >
                    <Volume2
                      className={`h-3.5 w-3.5 ${
                        audio.isPlaying && audio.activeSourceId === 'hero-greeting' ? 'animate-pulse' : ''
                      }`}
                    />
                    {audio.isPlaying && audio.activeSourceId === 'hero-greeting'
                      ? ui.pauseVoice
                      : greetingLoading
                        ? '...'
                        : ui.hearMedilo}
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </motion.section>
  );
}
