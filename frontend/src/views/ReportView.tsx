import { useEffect, useRef, useState, type FormEvent } from 'react';
import { motion } from 'framer-motion';
import {
  AlertOctagon,
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  FileText,
  GitCompareArrows,
  Lock,
  MessageSquare,
  Mic,
  Pause,
  Play,
  Send,
  Share2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  Volume2,
} from 'lucide-react';
import {
  askFollowup,
  compareReports,
  deleteReport,
  generateVoice,
  getUserHistory,
} from '../api/medilo';
import { ImagingScanPanel } from '../components/ImagingScanPanel';
import { MagneticButton } from '../components/MagneticButton';
import { ShareCardModal } from '../components/ShareCardModal';
import { SourceDrawer } from '../components/SourceDrawer';
import { TiltMetricCard } from '../components/TiltMetricCard';
import { VoiceWaveform } from '../components/VoiceWaveform';
import { getUiStrings } from '../i18n/translations';
import {
  LANGUAGE_META,
  type ClinicalMetric,
  type CompareResponse,
  type FollowupEvidence,
  type HistoryItem,
  type Language,
  type PrivacyMode,
  type ReportData,
} from '../types/medilo';

interface ReportViewProps {
  reportId: string;
  data: ReportData;
  audioUrl?: string | null;
  language: Language;
  privacyMode?: PrivacyMode;
  isSignedIn?: boolean;
  onLanguageChange?: (lang: Language) => Promise<void> | void;
  onReset: () => void;
  audio: {
    isPlaying: boolean;
    audioLevel: number;
    currentTime: number;
    duration: number;
    activeSourceId: string | null;
    unlockAudio?: () => void;
    playAudio: (
      url: string | null | undefined,
      sourceId: string,
      fallbackText?: string,
      lang?: Language
    ) => void;
    togglePlayPause: () => void;
  };
}

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  audioUrl?: string | null;
  evidence?: FollowupEvidence;
}

type StatusFilter = 'all' | 'green' | 'yellow' | 'red';

const STARTER_QUESTIONS: Record<Language, string[]> = {
  en: [
    'Which values need my attention first?',
    'What lifestyle steps can help improve these results?',
    'Explain this report simply for my family.',
  ],
  hi: [
    'सबसे पहले किन रिपोर्ट वैल्यू पर ध्यान देना चाहिए?',
    'इन नतीजों को बेहतर करने के लिए क्या बदलाव करें?',
    'इस रिपोर्ट को सरल भाषा में समझाएं।',
  ],
  ta: [
    'முதலில் எந்த மதிப்புகளில் கவனம் செலுத்த வேண்டும்?',
    'இந்த முடிவுகளை மேம்படுத்த என்ன வாழ்க்கை முறை மாற்றங்கள் உதவும்?',
    'என் குடும்பத்திற்கு இந்த அறிக்கையை எளிமையாக விளக்குங்கள்.',
  ],
  mr: [
    'प्रथम कोणत्या रिपोर्ट मूल्यांकडे लक्ष द्यावे?',
    'हे निकाल सुधारण्यासाठी जीवनशैलीत कोणते बदल करावेत?',
    'हा रिपोर्ट माझ्या कुटुंबासाठी सोप्या भाषेत समजावून सांगा.',
  ],
};

function extractReadingAndTarget(valueBadge: string, referenceRange?: string | null) {
  const raw = (valueBadge || '').trim();
  const match = raw.match(/^(.+?)\s*\((?:Normal|Ref(?:erence)?|Target|सामान्य)\s*:\s*([^)]+)\)\s*$/i);
  if (match) {
    return { reading: match[1].trim(), targetRange: referenceRange || match[2].trim() };
  }
  return { reading: raw, targetRange: referenceRange || null };
}

function buildSummaryDoctorScript(data: ReportData, language: Language): string {
  const name = data.patient_info?.name?.trim();
  const hasName = Boolean(name && name.toLowerCase() !== 'valued patient' && name.toLowerCase() !== 'n/a');
  const nextStep = data.keyFocus?.trim();
  if (language === 'hi') {
    const greeting = hasName ? `नमस्ते ${name}। ` : 'नमस्ते। ';
    const closing = nextStep ? ` आगे का सरल कदम: ${nextStep}` : '';
    return `${greeting}आइए आपकी रिपोर्ट को आसान भाषा में समझते हैं। ${data.narrative_summary}${closing}`;
  }
  const greeting = hasName ? `Hello ${name}. ` : 'Hello. ';
  const closing = nextStep ? ` Recommended next step: ${nextStep}` : '';
  return `${greeting}Here is your report explained in simple words. ${data.narrative_summary}${closing}`;
}

function buildMetricDoctorScript(metric: ClinicalMetric, language: Language): string {
  const { reading, targetRange } = extractReadingAndTarget(metric.value_badge, metric.reference_range);
  const tip = metric.senior_tip?.trim();
  if (language === 'hi') {
    const rangeText = targetRange ? `, जबकि सामान्य रूप से यह ${targetRange} के बीच होना चाहिए` : '';
    const tipText = tip ? ` एक आसान सुझाव: ${tip}` : '';
    return `आइए आपके ${metric.label} को समझते हैं। आपका मान ${reading} है${rangeText}। ${metric.description}${tipText}`;
  }
  const rangeText = targetRange ? `, while a healthy normal range should be ${targetRange}` : '';
  const tipText = tip ? ` Helpful tip: ${tip}` : '';
  return `Let us look at your ${metric.label}. Your reading is ${reading}${rangeText}. ${metric.description}${tipText}`;
}

export function ReportView({
  reportId,
  data,
  audioUrl,
  language,
  privacyMode = 'standard',
  isSignedIn = false,
  onLanguageChange,
  onReset,
  audio,
}: ReportViewProps) {
  const ui = getUiStrings(language);
  const [shareOpen, setShareOpen] = useState(false);
  const [sourceDrawer, setSourceDrawer] = useState<{
    open: boolean;
    page: number | null;
    snippet: string | null;
  }>({ open: false, page: null, snippet: null });
  const [priorReports, setPriorReports] = useState<HistoryItem[]>([]);
  const [compareTargetId, setCompareTargetId] = useState<string>('');
  const [compareResult, setCompareResult] = useState<CompareResponse | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [translatingLang, setTranslatingLang] = useState<Language | null>(null);
  const [summaryAudioCache, setSummaryAudioCache] = useState<Record<string, string | null>>({});
  const [metricAudioCache, setMetricAudioCache] = useState<Record<string, string | null>>({});
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [metricSearch, setMetricSearch] = useState('');
  const [summaryVoiceLoading, setSummaryVoiceLoading] = useState(false);
  const [speakingMetricIdx, setSpeakingMetricIdx] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState('');
  const [asking, setAsking] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const recognitionRef = useRef<{ stop: () => void } | null>(null);

  const isSummaryPlaying = audio.isPlaying && audio.activeSourceId === 'summary';
  const progressPct =
    audio.duration > 0 && audio.activeSourceId === 'summary'
      ? Math.min(100, (audio.currentTime / audio.duration) * 100)
      : 0;

  const metrics = data.clinical_metrics || [];
  const normalCount = metrics.filter((m) => (m.status || '').toLowerCase() === 'green').length;
  const attentionCount = metrics.filter((m) =>
    ['yellow', 'amber', 'orange'].includes((m.status || '').toLowerCase())
  ).length;
  const urgentCount = metrics.filter((m) => (m.status || '').toLowerCase() === 'red').length;

  const filteredMetrics = metrics.filter((m) => {
    const q = metricSearch.trim().toLowerCase();
    if (q) {
      const hay = `${m.label} ${m.value_badge} ${m.description}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    if (statusFilter === 'all') return true;
    const s = (m.status || '').toLowerCase();
    if (statusFilter === 'yellow') return ['yellow', 'amber', 'orange'].includes(s);
    return s === statusFilter;
  });

  const isLocalPrivacy = privacyMode === 'local_only';

  useEffect(() => {
    if (!isSignedIn || data.report_type === 'imaging') {
      return;
    }
    let active = true;
    getUserHistory()
      .then((list) => {
        if (!active) return;
        const others = list.filter(
          (item) => item.reportId !== reportId && item.reportType !== 'imaging' && item.metricCount > 0
        );
        setPriorReports(others);
        if (others.length > 0) {
          setCompareTargetId((prev) => prev || others[0].reportId);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [isSignedIn, reportId, data.report_type]);

  useEffect(() => {
    if (!compareTargetId || compareTargetId === reportId) {
      return;
    }
    let active = true;
    compareReports(reportId, compareTargetId, language)
      .then((res) => {
        if (active) setCompareResult(res);
      })
      .catch(() => {
        if (active) setCompareResult(null);
      })
      .finally(() => {
        if (active) setCompareLoading(false);
      });
    return () => {
      active = false;
    };
  }, [reportId, compareTargetId, language]);

  const visiblePriorReports = isSignedIn && data.report_type !== 'imaging' ? priorReports : [];
  const activeCompareResult =
    compareTargetId && compareTargetId !== reportId && compareResult?.currentReportId === reportId
      ? compareResult
      : null;

  const handlePlaySummary = async () => {
    audio.unlockAudio?.();
    if (audio.activeSourceId === 'summary') {
      audio.togglePlayPause();
      return;
    }
    const summaryScript = buildSummaryDoctorScript(data, language);
    if (isLocalPrivacy || (typeof navigator !== 'undefined' && !navigator.onLine)) {
      audio.playAudio(null, 'summary', summaryScript, language);
      return;
    }
    const cachedUrl = summaryAudioCache[language] ?? (language === 'en' || audioUrl ? audioUrl : undefined);
    if (cachedUrl) {
      audio.playAudio(cachedUrl, 'summary', summaryScript, language);
      return;
    }
    setSummaryVoiceLoading(true);
    try {
      const res = await generateVoice(summaryScript, language);
      if (res.audioUrl) {
        setSummaryAudioCache((prev) => ({ ...prev, [language]: res.audioUrl ?? null }));
      }
      audio.playAudio(res.audioUrl, 'summary', summaryScript, language);
    } catch {
      audio.playAudio(null, 'summary', summaryScript, language);
    } finally {
      setSummaryVoiceLoading(false);
    }
  };

  const handleMetricClick = async (metric: ClinicalMetric, idx: number) => {
    audio.unlockAudio?.();
    const cacheKey = `${language}:${idx}`;
    if (audio.activeSourceId === `metric-${idx}`) {
      audio.togglePlayPause();
      return;
    }
    const script = buildMetricDoctorScript(metric, language);
    if (isLocalPrivacy || (typeof navigator !== 'undefined' && !navigator.onLine)) {
      audio.playAudio(null, `metric-${idx}`, script, language);
      return;
    }
    const cachedUrl = metricAudioCache[cacheKey];
    if (cachedUrl) {
      audio.playAudio(cachedUrl, `metric-${idx}`, script, language);
      return;
    }
    setSpeakingMetricIdx(idx);
    try {
      const res = await generateVoice(script, language);
      if (res.audioUrl) {
        setMetricAudioCache((prev) => ({ ...prev, [cacheKey]: res.audioUrl ?? null }));
      }
      audio.playAudio(res.audioUrl, `metric-${idx}`, script, language);
    } catch {
      audio.playAudio(null, `metric-${idx}`, script, language);
    } finally {
      setSpeakingMetricIdx(null);
    }
  };

  const submitQuestion = async (qText: string) => {
    const trimmed = qText.trim();
    if (!trimmed || asking) return;
    audio.unlockAudio?.();
    setChatError(null);
    setAsking(true);

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      text: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setQuestion('');

    try {
      const res = await askFollowup(reportId, trimmed, language, false);
      const answerText = res.answer || res.error || 'Unable to generate an answer.';
      const msgId = `a-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        { id: msgId, role: 'assistant', text: answerText, audioUrl: res.audioUrl, evidence: res.evidence },
      ]);
      if (isLocalPrivacy || (typeof navigator !== 'undefined' && !navigator.onLine)) {
        audio.playAudio(null, msgId, answerText, language);
      } else {
        // Synthesize voice asynchronously so answer text renders immediately
        generateVoice(answerText, language)
          .then((voiceRes) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === msgId ? { ...m, audioUrl: voiceRes.audioUrl } : m))
            );
            audio.playAudio(voiceRes.audioUrl, msgId, answerText, language);
          })
          .catch(() => {
            audio.playAudio(null, msgId, answerText, language);
          });
      }
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Assistant request failed.');
    } finally {
      setAsking(false);
    }
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    submitQuestion(question);
  };

  const handleMicInput = () => {
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }

    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => unknown; webkitSpeechRecognition?: new () => unknown })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => unknown })
        .webkitSpeechRecognition;

    if (!SpeechRec) {
      setChatError(
        language === 'hi'
          ? 'इस ब्राउज़र में वॉइस टाइपिंग उपलब्ध नहीं है। कृपया टाइप करके पूछें।'
          : 'Voice dictation is not supported in this browser. Please type your question.'
      );
      return;
    }

    setChatError(null);
    const recognition = new SpeechRec() as {
      lang: string;
      interimResults: boolean;
      maxAlternatives: number;
      onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
      onerror: (ev: { error?: string }) => void;
      onend: () => void;
      start: () => void;
      stop: () => void;
    };
    recognitionRef.current = recognition;
    recognition.lang = LANGUAGE_META[language]?.speechLocale ?? 'en-IN';
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    setListening(true);

    recognition.onresult = (ev) => {
      const transcript = (ev.results?.[0]?.[0]?.transcript || '').trim();
      if (transcript) {
        setQuestion(transcript);
        submitQuestion(transcript);
      }
    };
    recognition.onerror = (ev) => {
      setListening(false);
      if (ev?.error === 'not-allowed') {
        setChatError(
          language === 'hi'
            ? 'माइक्रोफोन की अनुमति नहीं है। ब्राउज़र में माइक की अनुमति दें।'
            : 'Microphone access denied. Please allow microphone permission in your browser.'
        );
      } else if (ev?.error === 'no-speech') {
        setChatError(
          language === 'hi'
            ? 'आवाज़ सुनाई नहीं दी। कृपया फिर से बोलें।'
            : 'No speech detected. Please tap the mic and speak clearly.'
        );
      }
    };
    recognition.onend = () => {
      setListening(false);
      recognitionRef.current = null;
    };
    try {
      recognition.start();
    } catch {
      setListening(false);
      recognitionRef.current = null;
    }
  };

  return (
    <motion.section
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -12 }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      className="mx-auto max-w-6xl space-y-8"
    >
      {/* Critical Red-Flag Triage Escalation Banner */}
      {data.critical_triage?.level === 'critical' && (
        <div
          role="alert"
          className="rounded-2xl border-2 border-[#DC2626] bg-[#FEF2F2] p-5 text-[#7F1D1D] shadow-sm"
        >
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
            <div className="flex items-start gap-3">
              <AlertOctagon className="mt-0.5 h-6 w-6 shrink-0 text-[#DC2626]" />
              <div className="space-y-1.5">
                <h2 className="font-display text-lg font-bold text-[#991B1B]">
                  {data.critical_triage.headline}
                </h2>
                <p className="text-base leading-relaxed">{data.critical_triage.guidance}</p>
                {data.critical_triage.triggered_markers?.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {data.critical_triage.triggered_markers.map((tm) => (
                      <span
                        key={tm.label}
                        className="rounded-full border border-[#FCA5A5] bg-white px-3 py-0.5 font-mono text-xs font-bold text-[#991B1B]"
                      >
                        {tm.label}: {tm.value_badge}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={() =>
                audio.playAudio(
                  null,
                  'critical-triage',
                  `${data.critical_triage?.headline}. ${data.critical_triage?.guidance}`,
                  language
                )
              }
              className="inline-flex min-h-[44px] shrink-0 items-center gap-2 rounded-xl bg-[#DC2626] px-4 py-2 text-xs font-bold text-white hover:bg-[#B91C1C]"
            >
              <Volume2 className="h-4 w-4" />
              {language === 'hi' ? 'चेतावनी सुनें' : 'Hear Alert'}
            </button>
          </div>
        </div>
      )}

      {/* Medical Disclaimer Banner */}
      <div
        role="note"
        className="flex items-start gap-3 rounded-2xl border border-[#FDE68A] bg-[#FFFBEB] px-5 py-3.5 text-sm text-[#78350F]"
      >
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-[#D97706]" />
        <p className="leading-relaxed">
          <span className="font-semibold">{ui.disclaimerTitle}</span> {ui.disclaimerBody}
        </p>
      </div>

      {/* Top Patient & Action Bar */}
      <div className="observatory-card flex flex-col justify-between gap-5 rounded-2xl p-6 sm:flex-row sm:items-center">
        <div className="flex items-center gap-4">
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-[#1f2de6]/25 bg-[#eef2ff] font-display text-2xl font-bold text-[#1f2de6]">
            {(data.patient_info?.name?.[0] || 'P').toUpperCase()}
          </div>
          <div>
            <h1 className="font-display text-2xl font-bold text-[#0b0c0e] sm:text-3xl">
              {data.patient_info?.name || 'Patient Report'}
            </h1>
            <p className="mt-1 text-base text-[#5d6470]">
              {data.patient_info?.age} · {data.patient_info?.gender} ·{' '}
              {data.patient_info?.centre} ·{' '}
              <span className="font-mono text-sm font-semibold text-[#1f2de6]">
                {reportId.slice(0, 8).toUpperCase()}
              </span>
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {privacyMode !== 'standard' && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#059669]/30 bg-[#ecfdf5] px-3 py-1.5 text-xs font-bold text-[#065f46]">
              {privacyMode === 'local_only' ? (
                <Lock className="h-3.5 w-3.5" />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5" />
              )}
              {privacyMode === 'local_only'
                ? language === 'hi'
                  ? 'लोकल-ओनली'
                  : 'Local-Only'
                : language === 'hi'
                  ? 'PII छिपाया गया'
                  : 'PII Masked'}
            </span>
          )}
          <button
            type="button"
            onClick={() => setSourceDrawer({ open: true, page: 1, snippet: null })}
            className="inline-flex min-h-[48px] items-center gap-2 rounded-xl border border-[#d0d5dd] bg-white px-4 py-2.5 text-sm font-bold text-[#0b0c0e] transition-colors hover:border-[#1f2de6] hover:text-[#1f2de6]"
          >
            <FileText className="h-4 w-4 text-[#1f2de6]" />
            {language === 'hi' ? 'मूल पृष्ठ' : 'Source Pages'}
          </button>
          {onLanguageChange && (
            <div
              role="group"
              aria-label="Switch report and voice language"
              className="inline-flex items-center rounded-xl border border-[#d0d5dd] bg-[#eef0f3] p-1"
            >
              {(['en', 'hi'] as const).map((lang) => (
                <button
                  key={lang}
                  type="button"
                  disabled={translatingLang !== null}
                  onClick={async () => {
                    if (lang === language) return;
                    setTranslatingLang(lang);
                    try {
                      await onLanguageChange(lang);
                    } catch {
                      setChatError(
                        lang === 'hi'
                          ? 'रिपोर्ट अनुवाद करने में समस्या हुई। कृपया पुनः प्रयास करें।'
                          : 'Could not translate report right now. Please try again.'
                      );
                    } finally {
                      setTranslatingLang(null);
                    }
                  }}
                  className={`min-h-[38px] rounded-lg px-3 text-xs font-bold transition-colors disabled:opacity-60 ${
                    language === lang
                      ? 'bg-[#1f2de6] text-white'
                      : 'text-[#5d6470] hover:text-[#0b0c0e]'
                  }`}
                >
                  {translatingLang === lang ? ui.translating : lang === 'en' ? 'EN' : 'हिन्दी'}
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            onClick={() => setShareOpen(true)}
            className="inline-flex min-h-[48px] items-center gap-2 rounded-xl border border-[#d0d5dd] bg-[#eef0f3] px-4 py-2.5 text-sm font-bold text-[#0b0c0e] transition-colors hover:border-[#1f2de6] hover:text-[#1f2de6]"
          >
            <Share2 className="h-4 w-4 text-[#1f2de6]" />
            {ui.shareCard}
          </button>
          {!confirmDelete ? (
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              className="inline-flex min-h-[48px] items-center gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-sm font-bold text-[#991B1B] transition-colors hover:border-[#DC2626] hover:bg-[#FEE2E2]"
            >
              <Trash2 className="h-4 w-4" />
              {ui.deleteReport}
            </button>
          ) : (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={deleting}
                onClick={async () => {
                  setDeleting(true);
                  try {
                    await deleteReport(reportId);
                  } finally {
                    setDeleting(false);
                    onReset();
                  }
                }}
                className="inline-flex min-h-[48px] items-center gap-1.5 rounded-xl bg-[#DC2626] px-4 py-2.5 text-sm font-bold text-white transition-colors hover:bg-[#B91C1C] disabled:opacity-50"
              >
                {deleting ? '...' : ui.confirmDelete}
              </button>
              <button
                type="button"
                onClick={() => setConfirmDelete(false)}
                className="inline-flex min-h-[48px] items-center rounded-xl border border-[#d0d5dd] px-3 py-2.5 text-sm font-bold text-[#5d6470] hover:text-[#0b0c0e]"
              >
                {ui.cancel}
              </button>
            </div>
          )}
          <button
            type="button"
            onClick={onReset}
            className="inline-flex min-h-[48px] items-center gap-2 rounded-xl border border-[#d0d5dd] bg-white px-4 py-2.5 text-sm font-bold text-[#5d6470] transition-colors hover:border-[#1f2de6] hover:text-[#0b0c0e]"
          >
            <ArrowLeft className="h-4 w-4" />
            {ui.newReport}
          </button>
        </div>
      </div>

      {/* Narrative Summary + Murf Voice Console */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="observatory-card flex flex-col justify-between gap-6 rounded-2xl p-6 sm:p-8 lg:col-span-8">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-2xl font-bold text-[#0b0c0e]">
                {ui.summaryTitle}
              </h2>
              <span className="rounded-full border border-[#1f2de6]/30 bg-[#eef2ff] px-3.5 py-1 text-xs font-bold text-[#1f2de6]">
                {LANGUAGE_META[language]?.nativeLabel ?? 'English'} · {ui.audioReady}
              </span>
            </div>
            <p className="text-lg leading-relaxed text-[#0b0c0e]">{data.narrative_summary}</p>
          </div>

          {/* Murf AI Acoustic Console */}
          <div className="flex flex-col gap-4 rounded-xl border border-[#d0d5dd] bg-[#eef0f3] p-4 sm:flex-row sm:items-center">
            <MagneticButton
              type="button"
              disabled={summaryVoiceLoading}
              onClick={handlePlaySummary}
              className="inline-flex min-h-[48px] shrink-0 items-center justify-center rounded-xl bg-[#1f2de6] px-5 py-2.5 font-display text-sm font-bold text-white shadow-sm hover:bg-[#1723bd] disabled:opacity-60"
            >
              {isSummaryPlaying ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
              {summaryVoiceLoading
                ? language === 'hi'
                  ? 'तैयार हो रहा है...'
                  : 'Preparing...'
                : isSummaryPlaying
                  ? ui.pauseVoice
                  : ui.listenSummary}
            </MagneticButton>

            <div className="flex flex-1 items-center gap-4">
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-[#d0d5dd]">
                <div
                  className="h-full rounded-full bg-[#1f2de6] transition-all duration-150"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
              <VoiceWaveform isPlaying={isSummaryPlaying} audioLevel={audio.audioLevel} bars={20} />
            </div>
          </div>
        </div>

        {/* Urgent Action & Clinical Focus */}
        <div className="space-y-6 lg:col-span-4">
          {data.urgent_action?.title && (
            <div className="observatory-card rounded-2xl border-[#FDE68A] bg-[#FFFBEB] p-6">
              <div className="flex items-center gap-2.5 text-[#92400E]">
                <AlertTriangle className="h-5 w-5 shrink-0 text-[#D97706]" />
                <h3 className="font-display text-lg font-bold">{data.urgent_action.title}</h3>
              </div>
              <p className="mt-2.5 text-base leading-relaxed text-[#78350F]">
                {data.urgent_action.description}
              </p>
            </div>
          )}

          {(data.aiInsight || data.keyFocus) && (
            <div className="observatory-card rounded-2xl p-6">
              <div className="flex items-center gap-2.5 text-[#1f2de6]">
                <Sparkles className="h-5 w-5 shrink-0" />
                <h3 className="font-display text-lg font-bold text-[#0b0c0e]">{ui.clinicalFocus}</h3>
              </div>
              {data.keyFocus && (
                <p className="mt-2.5 text-base font-semibold text-[#0b0c0e]">{data.keyFocus}</p>
              )}
              {data.aiInsight && (
                <p className="mt-2 text-sm leading-relaxed text-[#5d6470]">{data.aiInsight}</p>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Medical Imaging Viewer OR Biomarker Spectrum Grid */}
      {data.report_type === 'imaging' && data.imaging_findings ? (
        <ImagingScanPanel data={data} language={language} />
      ) : (
        <div className="space-y-5">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h2 className="font-display text-2xl font-bold text-[#0b0c0e]">{ui.biomarkersTitle}</h2>
            <p className="text-sm text-[#5d6470]">
              {ui.biomarkersSubtitle}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {metrics.length > 3 && (
              <input
                type="search"
                value={metricSearch}
                onChange={(e) => setMetricSearch(e.target.value)}
                placeholder={language === 'hi' ? 'मापदंड खोजें...' : 'Search biomarkers...'}
                aria-label="Search biomarkers"
                className="min-h-[40px] w-44 rounded-xl border border-[#d0d5dd] bg-white px-3 text-xs font-medium text-[#0b0c0e] placeholder-[#5d6470] focus:border-[#1f2de6]"
              />
            )}
            {(
              [
                { id: 'all', label: `${ui.filterAll} (${metrics.length})` },
                { id: 'green', label: `${ui.statusNormal} (${normalCount})` },
                { id: 'yellow', label: `${ui.statusAttention} (${attentionCount})` },
                { id: 'red', label: `${ui.statusUrgent} (${urgentCount})` },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStatusFilter(tab.id)}
                className={`min-h-[40px] rounded-xl border px-3.5 text-xs font-bold transition-all ${
                  statusFilter === tab.id
                    ? 'border-[#1f2de6] bg-[#1f2de6] text-white shadow-sm'
                    : 'border-[#d0d5dd] bg-white text-[#5d6470] hover:border-[#1f2de6]/50 hover:text-[#0b0c0e]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filteredMetrics.map((metric, idx) => {
            const active =
              speakingMetricIdx === idx ||
              (audio.isPlaying && audio.activeSourceId === `metric-${idx}`);
            return (
              <TiltMetricCard
                key={`${metric.label}-${idx}`}
                metric={metric}
                index={idx}
                active={active}
                language={language}
                onClick={() => handleMetricClick(metric, idx)}
                onInspectSource={(page, snippet) =>
                  setSourceDrawer({ open: true, page, snippet })
                }
              />
            );
          })}
        </div>
      </div>
      )}

      {/* Longitudinal Comparison ("What Changed?") */}
      {visiblePriorReports.length > 0 && data.report_type !== 'imaging' && (
        <div className="observatory-card space-y-4 rounded-2xl p-6 sm:p-8">
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div className="flex items-center gap-3">
              <GitCompareArrows className="h-6 w-6 text-[#1f2de6]" />
              <div>
                <h2 className="font-display text-2xl font-bold text-[#0b0c0e]">
                  {language === 'hi' ? 'पिछली रिपोर्ट से तुलना (क्या बदला?)' : 'What Changed Since Your Prior Report'}
                </h2>
                <p className="text-sm text-[#5d6470]">
                  {language === 'hi'
                    ? 'समय के साथ सुधार या ध्यान देने योग्य बदलाव देखें।'
                    : 'Compare canonical biomarkers against an earlier saved report.'}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                value={compareTargetId}
                onChange={(e) => {
                  setCompareLoading(true);
                  setCompareTargetId(e.target.value);
                }}
                aria-label="Select prior report to compare"
                className="min-h-[42px] rounded-xl border border-[#d0d5dd] bg-white px-3 text-xs font-semibold text-[#0b0c0e] focus:border-[#1f2de6]"
              >
                {visiblePriorReports.map((item) => (
                  <option key={item.reportId} value={item.reportId}>
                    {item.filename} ({item.createdAt ? item.createdAt.slice(0, 10) : ''})
                  </option>
                ))}
              </select>
              {activeCompareResult && (
                <button
                  type="button"
                  onClick={() => audio.playAudio(null, 'compare-summary', activeCompareResult.summary, language)}
                  className="inline-flex min-h-[42px] items-center gap-1.5 rounded-xl border border-[#1f2de6]/30 bg-[#eef2ff] px-3.5 text-xs font-bold text-[#1f2de6] hover:bg-[#dfe6ff]"
                >
                  <Volume2 className="h-3.5 w-3.5" />
                  {language === 'hi' ? 'सुनें' : 'Listen'}
                </button>
              )}
            </div>
          </div>

          {compareLoading && (
            <p className="text-sm text-[#5d6470]">
              {language === 'hi' ? 'तुलना तैयार की जा रही है...' : 'Comparing biomarker readings...'}
            </p>
          )}

          {activeCompareResult && !compareLoading && (
            <div className="space-y-4">
              <div className="rounded-xl border border-[#d0d5dd] bg-[#eef0f3] px-4 py-3 text-base font-medium text-[#0b0c0e]">
                {activeCompareResult.summary}
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {activeCompareResult.items.slice(0, 9).map((item) => {
                  const badgeStyle =
                    item.changeType === 'improved'
                      ? 'border-[#a7f3d0] bg-[#ecfdf5] text-[#065f46]'
                      : item.changeType === 'worsened'
                        ? 'border-[#fecaca] bg-[#fef2f2] text-[#991b1b]'
                        : 'border-[#d0d5dd] bg-[#f8fafc] text-[#5d6470]';
                  return (
                    <div
                      key={item.marker}
                      className="flex items-center justify-between gap-2 rounded-xl border border-[#d0d5dd] bg-white px-3.5 py-2.5"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-bold text-[#0b0c0e]">{item.marker}</p>
                        <p className="font-mono text-xs text-[#5d6470]">
                          {item.previousValue || '—'} → {item.currentValue || '—'}
                        </p>
                      </div>
                      <span className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${badgeStyle}`}>
                        {item.delta !== null && item.delta !== undefined
                          ? `${item.delta > 0 ? '+' : ''}${item.delta}`
                          : item.changeType}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Talk to Report Co-Pilot */}
      <div className="observatory-card rounded-2xl p-6 sm:p-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <MessageSquare className="h-6 w-6 text-[#1f2de6]" />
            <h2 className="font-display text-2xl font-bold text-[#0b0c0e]">{ui.askTitle}</h2>
          </div>

          <div className="flex items-center gap-2.5">
            {listening ? (
              <span className="inline-flex items-center gap-2 rounded-full border border-[#DC2626]/40 bg-[#FEF2F2] px-3 py-1 text-xs font-bold text-[#DC2626]">
                <span className="h-2 w-2 animate-ping rounded-full bg-[#DC2626]" />
                {language === 'hi' ? 'सुन रहे हैं...' : 'Listening...'}
              </span>
            ) : asking ? (
              <span className="inline-flex items-center gap-2 rounded-full border border-[#0284C7]/35 bg-[#F0F9FF] px-3 py-1 text-xs font-bold text-[#0369A1]">
                <span className="h-2 w-2 animate-pulse rounded-full bg-[#0284C7]" />
                {ui.thinking}
              </span>
            ) : audio.isPlaying ? (
              <span className="inline-flex items-center gap-2 rounded-full border border-[#1f2de6]/35 bg-[#eef2ff] px-3 py-1 text-xs font-bold text-[#065F46]">
                <VoiceWaveform isPlaying={true} audioLevel={audio.audioLevel} bars={8} />
                {language === 'hi' ? 'मेडिलो बोल रहा है' : 'Medilo Speaking'}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#d0d5dd] bg-[#eef0f3] px-3 py-1 text-xs font-semibold text-[#5d6470]">
                <Mic className="h-3.5 w-3.5 text-[#1f2de6]" />
                {language === 'hi' ? 'बोलकर पूछने के लिए माइक दबाएं' : 'Tap mic to talk live'}
              </span>
            )}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {STARTER_QUESTIONS[language].map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => submitQuestion(q)}
              disabled={asking}
              className="rounded-xl border border-[#d0d5dd] bg-[#eef0f3] px-3.5 py-2 text-sm font-medium text-[#0b0c0e] transition-colors hover:border-[#1f2de6] hover:bg-[#eef2ff]"
            >
              {q}
            </button>
          ))}
        </div>

        {messages.length > 0 && (
          <div className="mt-6 max-h-80 space-y-3 overflow-y-auto pr-1">
            {messages.map((msg) => (
              <motion.div
                key={msg.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className={`rounded-xl p-4 text-base leading-relaxed ${
                  msg.role === 'user'
                    ? 'ml-auto max-w-2xl border border-[#1f2de6]/30 bg-[#eef2ff] text-[#0b0c0e]'
                    : 'mr-auto max-w-3xl border border-[#d0d5dd] bg-[#f8f9fb] text-[#0b0c0e]'
                }`}
              >
                <p>{msg.text}</p>
                {msg.role === 'assistant' && msg.evidence && (
                  <div className="mt-3 space-y-2 border-t border-[#d0d5dd] pt-2.5 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      {msg.evidence.source_type === 'general_knowledge' ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-[#FDE68A] bg-[#FFFBEB] px-2.5 py-0.5 font-bold text-[#92400E]">
                          <AlertTriangle className="h-3 w-3" />
                          {ui.generalKnowledge}
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full border border-[#A7F3D0] bg-[#eef2ff] px-2.5 py-0.5 font-bold text-[#065F46]">
                          <CheckCircle2 className="h-3 w-3" />
                          {msg.evidence.source_type === 'pageindex'
                            ? ui.groundedPageIndex
                            : ui.groundedReport}
                        </span>
                      )}
                    </div>
                    {msg.evidence.sources?.length > 0 && (
                      <div className="space-y-1">
                        {msg.evidence.sources.map((src, sIdx) => (
                          <button
                            key={`${msg.id}-src-${sIdx}`}
                            type="button"
                            onClick={() =>
                              setSourceDrawer({
                                open: true,
                                page: src.page ?? 1,
                                snippet: src.snippet,
                              })
                            }
                            className="flex w-full items-start gap-2 rounded-lg border border-[#d0d5dd] bg-white px-2.5 py-1.5 text-left text-[11px] text-[#5d6470] transition-colors hover:border-[#1f2de6]"
                          >
                            <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#1f2de6]" />
                            <div>
                              {src.page && (
                                <span className="mr-1.5 font-bold text-[#1f2de6]">
                                  {ui.pageLabel} {src.page}:
                                </span>
                              )}
                              <span className="font-mono text-[#0b0c0e]">“{src.snippet}”</span>
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {msg.role === 'assistant' && (
                  <button
                    type="button"
                    onClick={() => audio.playAudio(msg.audioUrl, msg.id, msg.text, language)}
                    className="mt-2.5 inline-flex items-center gap-1.5 text-xs font-bold text-[#1f2de6] hover:underline"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    {ui.replayVoice}
                  </button>
                )}
              </motion.div>
            ))}
          </div>
        )}

        {chatError && (
          <p className="mt-4 text-sm font-semibold text-[#DC2626]" role="alert">
            {chatError}
          </p>
        )}

        <form onSubmit={handleFormSubmit} className="mt-5 flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={LANGUAGE_META[language]?.placeholder ?? LANGUAGE_META.en.placeholder}
            className="min-h-[52px] flex-1 rounded-xl border border-[#d0d5dd] bg-[#eef0f3] px-4 text-base text-[#0b0c0e] placeholder-[#5C706B]"
          />
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleMicInput}
              aria-label="Speak your question"
              className={`flex min-h-[52px] min-w-[52px] items-center justify-center rounded-xl border transition-colors ${
                listening
                  ? 'animate-pulse border-[#DC2626] bg-[#FEF2F2] text-[#DC2626]'
                  : 'border-[#d0d5dd] bg-[#eef0f3] text-[#0b0c0e] hover:border-[#1f2de6]'
              }`}
            >
              <Mic className="h-5 w-5" />
            </button>
            <MagneticButton
              type="submit"
              disabled={!question.trim() || asking}
              className="inline-flex min-h-[52px] items-center justify-center rounded-xl bg-[#1f2de6] px-6 font-display text-sm font-bold text-white hover:bg-[#1723bd] disabled:opacity-45"
            >
              {asking ? ui.thinking : ui.askButton}
              <Send className="h-4 w-4" />
            </MagneticButton>
          </div>
        </form>
      </div>

      <ShareCardModal
        open={shareOpen}
        onClose={() => setShareOpen(false)}
        reportId={reportId}
        data={data}
        language={language}
      />

      <SourceDrawer
        open={sourceDrawer.open}
        reportId={reportId}
        initialPage={sourceDrawer.page}
        highlightSnippet={sourceDrawer.snippet}
        language={language}
        onClose={() => setSourceDrawer((prev) => ({ ...prev, open: false }))}
      />
    </motion.section>
  );
}
