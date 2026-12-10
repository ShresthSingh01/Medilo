import { useState, type FormEvent } from 'react';
import { motion } from 'framer-motion';
import {
  AlertTriangle,
  ArrowLeft,
  MessageSquare,
  Mic,
  Pause,
  Play,
  Send,
  Share2,
  Sparkles,
  Volume2,
} from 'lucide-react';
import { askFollowup, checkRateLimit, generateVoice } from '../api/medilo';
import { MagneticButton } from '../components/MagneticButton';
import { ShareCardModal } from '../components/ShareCardModal';
import { TiltMetricCard } from '../components/TiltMetricCard';
import { VoiceWaveform } from '../components/VoiceWaveform';
import type { ClinicalMetric, Language, ReportData } from '../types/medilo';

interface ReportViewProps {
  reportId: string;
  data: ReportData;
  audioUrl?: string | null;
  language: Language;
  onReset: () => void;
  audio: {
    isPlaying: boolean;
    audioLevel: number;
    currentTime: number;
    duration: number;
    activeSourceId: string | null;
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
};

export function ReportView({
  reportId,
  data,
  audioUrl,
  language,
  onReset,
  audio,
}: ReportViewProps) {
  const [shareOpen, setShareOpen] = useState(false);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [speakingMetricIdx, setSpeakingMetricIdx] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState('');
  const [asking, setAsking] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [listening, setListening] = useState(false);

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
    if (statusFilter === 'all') return true;
    const s = (m.status || '').toLowerCase();
    if (statusFilter === 'yellow') return ['yellow', 'amber', 'orange'].includes(s);
    return s === statusFilter;
  });

  const handlePlaySummary = () => {
    if (audio.activeSourceId === 'summary') {
      audio.togglePlayPause();
    } else {
      audio.playAudio(audioUrl, 'summary', data.narrative_summary, language);
    }
  };

  const handleMetricClick = async (metric: ClinicalMetric, idx: number) => {
    setSpeakingMetricIdx(idx);
    const script = `${metric.label}: ${metric.value_badge}. ${metric.description}`;
    try {
      const res = await generateVoice(script, language);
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
      const rate = await checkRateLimit(reportId, trimmed);
      if (!rate.allowed) {
        setChatError(
          `Rate limit reached. Please wait ${rate.retry_after || 30}s before asking again.`
        );
        setAsking(false);
        return;
      }

      const res = await askFollowup(reportId, trimmed, language);
      const answerText = res.answer || res.error || 'Unable to generate an answer.';
      const msgId = `a-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        { id: msgId, role: 'assistant', text: answerText, audioUrl: res.audioUrl },
      ]);
      audio.playAudio(res.audioUrl, msgId, answerText, language);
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
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => unknown; webkitSpeechRecognition?: new () => unknown })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => unknown })
        .webkitSpeechRecognition;

    if (!SpeechRec) {
      setChatError('Voice dictation is not supported in this browser.');
      return;
    }

    const recognition = new SpeechRec() as {
      lang: string;
      interimResults: boolean;
      onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
      onerror: () => void;
      onend: () => void;
      start: () => void;
    };
    recognition.lang = language === 'hi' ? 'hi-IN' : 'en-IN';
    recognition.interimResults = false;
    setListening(true);
    recognition.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || '';
      if (transcript) {
        setQuestion(transcript);
      }
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    recognition.start();
  };

  return (
    <motion.section
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -12 }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      className="mx-auto max-w-6xl space-y-8"
    >
      {/* Top Patient & Action Bar */}
      <div className="observatory-card flex flex-col justify-between gap-5 rounded-2xl p-6 sm:flex-row sm:items-center">
        <div className="flex items-center gap-4">
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-[#2DD4BF]/35 bg-[#2DD4BF]/15 font-display text-2xl font-bold text-[#2DD4BF]">
            {(data.patient_info?.name?.[0] || 'P').toUpperCase()}
          </div>
          <div>
            <h1 className="font-display text-2xl font-bold text-[#F8FAFC] sm:text-3xl">
              {data.patient_info?.name || 'Patient Report'}
            </h1>
            <p className="mt-1 text-base text-[#94A3B8]">
              {data.patient_info?.age} · {data.patient_info?.gender} ·{' '}
              {data.patient_info?.centre} ·{' '}
              <span className="font-mono text-sm text-[#2DD4BF]">
                {reportId.slice(0, 8).toUpperCase()}
              </span>
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => setShareOpen(true)}
            className="inline-flex min-h-[48px] items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/80 px-4 py-2.5 text-sm font-semibold text-[#F8FAFC] transition-colors hover:border-[#2DD4BF]/50"
          >
            <Share2 className="h-4 w-4 text-[#2DD4BF]" />
            Share Card
          </button>
          <button
            type="button"
            onClick={onReset}
            className="inline-flex min-h-[48px] items-center gap-2 rounded-xl border border-slate-700/80 px-4 py-2.5 text-sm font-semibold text-[#94A3B8] transition-colors hover:text-[#F8FAFC]"
          >
            <ArrowLeft className="h-4 w-4" />
            New Report
          </button>
        </div>
      </div>

      {/* Narrative Summary + Murf Voice Console */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="observatory-card flex flex-col justify-between gap-6 rounded-2xl p-6 sm:p-8 lg:col-span-8">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-2xl font-bold text-[#F8FAFC]">
                Plain-Language Summary
              </h2>
              <span className="rounded-full border border-[#2DD4BF]/35 bg-[#2DD4BF]/10 px-3.5 py-1 text-xs font-semibold text-[#2DD4BF]">
                {language === 'hi' ? 'हिन्दी Audio Ready' : 'English Audio Ready'}
              </span>
            </div>
            <p className="text-lg leading-relaxed text-[#E2E8F0]">{data.narrative_summary}</p>
          </div>

          {/* Murf AI Acoustic Console */}
          <div className="flex flex-col gap-4 rounded-xl border border-slate-700/60 bg-slate-900/75 p-4 sm:flex-row sm:items-center">
            <MagneticButton
              type="button"
              onClick={handlePlaySummary}
              className="inline-flex min-h-[48px] shrink-0 items-center justify-center rounded-xl bg-[#2DD4BF] px-5 py-2.5 font-display text-sm font-bold text-[#05080F] hover:bg-[#5EEAD4]"
            >
              {isSummaryPlaying ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
              {isSummaryPlaying ? 'Pause Voice' : 'Listen to Summary'}
            </MagneticButton>

            <div className="flex flex-1 items-center gap-4">
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full rounded-full bg-[#2DD4BF] transition-all duration-150"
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
            <div className="observatory-card rounded-2xl border-[#F59E0B]/35 bg-[#F59E0B]/5 p-6">
              <div className="flex items-center gap-2.5 text-[#FBBF24]">
                <AlertTriangle className="h-5 w-5 shrink-0" />
                <h3 className="font-display text-lg font-bold">{data.urgent_action.title}</h3>
              </div>
              <p className="mt-2.5 text-base leading-relaxed text-[#E2E8F0]">
                {data.urgent_action.description}
              </p>
            </div>
          )}

          {(data.aiInsight || data.keyFocus) && (
            <div className="observatory-card rounded-2xl p-6">
              <div className="flex items-center gap-2.5 text-[#2DD4BF]">
                <Sparkles className="h-5 w-5 shrink-0" />
                <h3 className="font-display text-lg font-bold text-[#F8FAFC]">Clinical Focus</h3>
              </div>
              {data.keyFocus && (
                <p className="mt-2.5 text-base font-medium text-[#E2E8F0]">{data.keyFocus}</p>
              )}
              {data.aiInsight && (
                <p className="mt-2 text-sm leading-relaxed text-[#94A3B8]">{data.aiInsight}</p>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Biomarker Spectrum Filter + 3D Tilt Bento Grid */}
      <div className="space-y-5">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h2 className="font-display text-2xl font-bold text-[#F8FAFC]">Clinical Biomarkers</h2>
            <p className="text-sm text-[#94A3B8]">
              Hover for 3D depth · Click any card to hear a voice explanation
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {(
              [
                { id: 'all', label: `All (${metrics.length})` },
                { id: 'green', label: `Normal (${normalCount})` },
                { id: 'yellow', label: `Attention (${attentionCount})` },
                { id: 'red', label: `Urgent (${urgentCount})` },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setStatusFilter(tab.id)}
                className={`min-h-[40px] rounded-xl border px-3.5 text-xs font-semibold transition-all ${
                  statusFilter === tab.id
                    ? 'border-[#2DD4BF] bg-[#2DD4BF]/15 text-[#2DD4BF]'
                    : 'border-slate-700/80 bg-slate-900/60 text-[#94A3B8] hover:text-[#F8FAFC]'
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
                onClick={() => handleMetricClick(metric, idx)}
              />
            );
          })}
        </div>
      </div>

      {/* Talk to Report Co-Pilot */}
      <div className="observatory-card rounded-2xl p-6 sm:p-8">
        <div className="flex items-center gap-3">
          <MessageSquare className="h-6 w-6 text-[#2DD4BF]" />
          <h2 className="font-display text-2xl font-bold text-[#F8FAFC]">Ask About Your Report</h2>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {STARTER_QUESTIONS[language].map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => submitQuestion(q)}
              disabled={asking}
              className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3.5 py-2 text-sm text-[#CBD5E1] transition-colors hover:border-[#2DD4BF]/50 hover:text-[#F8FAFC]"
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
                    ? 'ml-auto max-w-2xl border border-[#2DD4BF]/30 bg-[#2DD4BF]/10 text-[#F8FAFC]'
                    : 'mr-auto max-w-3xl border border-slate-700/60 bg-slate-900/75 text-[#E2E8F0]'
                }`}
              >
                <p>{msg.text}</p>
                {msg.role === 'assistant' && (
                  <button
                    type="button"
                    onClick={() => audio.playAudio(msg.audioUrl, msg.id, msg.text, language)}
                    className="mt-2.5 inline-flex items-center gap-1.5 text-xs font-semibold text-[#2DD4BF] hover:underline"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    Replay voice answer
                  </button>
                )}
              </motion.div>
            ))}
          </div>
        )}

        {chatError && (
          <p className="mt-4 text-sm font-medium text-[#FDA4AF]" role="alert">
            {chatError}
          </p>
        )}

        <form onSubmit={handleFormSubmit} className="mt-5 flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={
              language === 'hi'
                ? 'अपनी रिपोर्ट के बारे में कोई सवाल पूछें...'
                : 'Ask a follow-up question about your lab values...'
            }
            className="min-h-[52px] flex-1 rounded-xl border border-slate-700 bg-slate-900/80 px-4 text-base text-[#F8FAFC] placeholder-[#64748B]"
          />
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleMicInput}
              aria-label="Speak your question"
              className={`flex min-h-[52px] min-w-[52px] items-center justify-center rounded-xl border transition-colors ${
                listening
                  ? 'animate-pulse border-[#FB7185] bg-[#FB7185]/20 text-[#FB7185]'
                  : 'border-slate-700 bg-slate-800/80 text-[#CBD5E1] hover:border-[#2DD4BF]/50'
              }`}
            >
              <Mic className="h-5 w-5" />
            </button>
            <MagneticButton
              type="submit"
              disabled={!question.trim() || asking}
              className="inline-flex min-h-[52px] items-center justify-center rounded-xl bg-[#2DD4BF] px-6 font-display text-sm font-bold text-[#05080F] hover:bg-[#5EEAD4] disabled:opacity-45"
            >
              {asking ? 'Thinking...' : 'Ask'}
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
      />
    </motion.section>
  );
}
