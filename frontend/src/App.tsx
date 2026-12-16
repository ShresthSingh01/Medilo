import { useCallback, useEffect, useState } from 'react';
import { AnimatePresence } from 'framer-motion';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import Lenis from 'lenis';
import { History, LogOut, Stethoscope, User, WifiOff } from 'lucide-react';
import {
  getCurrentUser,
  getReport,
  loadDemoReport,
  logoutUser,
  translateReport,
  uploadReport,
} from './api/medilo';
import { BioAcousticStage } from './components/BioAcousticStage';
import { BootPreloader } from './components/BootPreloader';
import { HistorySheet } from './components/HistorySheet';
import { useMurfAudio } from './hooks/useMurfAudio';
import type { AuthUser, CoreMode, Language, PrivacyMode, ReportData } from './types/medilo';
import { AnalyzingView } from './views/AnalyzingView';
import { AuthView } from './views/AuthView';
import { ReportView } from './views/ReportView';
import { UploadView } from './views/UploadView';

type AppStage = 'upload' | 'analyzing' | 'report';

export function App() {
  const [stage, setStage] = useState<AppStage>('upload');
  const [language, setLanguage] = useState<Language>('en');
  const [reportId, setReportId] = useState<string | null>(null);
  const [reportData, setReportData] = useState<ReportData | null>(null);
  const [summaryAudioUrl, setSummaryAudioUrl] = useState<string | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isLoadingDemo, setIsLoadingDemo] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [pulseKey, setPulseKey] = useState(0);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [privacyMode, setPrivacyMode] = useState<PrivacyMode>('standard');
  const [isOnline, setIsOnline] = useState(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );

  const audio = useMurfAudio();

  useEffect(() => {
    const onOnline = () => setIsOnline(true);
    const onOffline = () => setIsOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  useEffect(() => {
    getCurrentUser()
      .then(setUser)
      .catch(() => {})
      .finally(() => setAuthChecked(true));
  }, []);

  useEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const lenis = new Lenis({
      duration: 1.1,
      smoothWheel: true,
    });
    lenis.on('scroll', ScrollTrigger.update);
    let rafId = 0;
    const raf = (time: number) => {
      lenis.raf(time);
      rafId = requestAnimationFrame(raf);
    };
    rafId = requestAnimationFrame(raf);
    return () => {
      cancelAnimationFrame(rafId);
      lenis.destroy();
    };
  }, []);

  const triggerPulse = useCallback(() => {
    setPulseKey((k) => k + 1);
  }, []);

  const handleUpload = async (
    file: File,
    lang: Language,
    options?: { redactPii?: boolean; localOnly?: boolean }
  ) => {
    setUploadError(null);
    setReportId(null);
    setLanguage(lang);
    setPrivacyMode(
      options?.localOnly ? 'local_only' : options?.redactPii ? 'redacted' : 'standard'
    );
    setIsUploading(true);
    setStage('analyzing');
    try {
      const res = await uploadReport(file, lang, options);
      setReportId(res.reportId);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Failed to upload report.');
    } finally {
      setIsUploading(false);
    }
  };

  const handleDemo = async (lang: Language) => {
    setUploadError(null);
    setIsLoadingDemo(true);
    try {
      const res = await loadDemoReport(lang);
      if (res.reportId && res.data) {
        setReportId(res.reportId);
        setReportData(res.data);
        setSummaryAudioUrl(res.audioUrl ?? null);
        setPrivacyMode(res.privacyMode ?? 'standard');
        setLanguage(lang);
        setStage('report');
      }
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Unable to load sample report.');
    } finally {
      setIsLoadingDemo(false);
    }
  };

  const handleReportReady = useCallback(async () => {
    if (!reportId) return;
    try {
      const res = await getReport(reportId);
      if (res.ready && res.data) {
        setReportData(res.data);
        setSummaryAudioUrl(res.audioUrl ?? null);
        setPrivacyMode(res.privacyMode ?? 'standard');
        setStage('report');
      }
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Unable to load report.');
    }
  }, [reportId]);

  const handleReportLanguageChange = async (nextLang: Language) => {
    if (nextLang === language) return;
    audio.stop();
    if (!reportId) {
      setLanguage(nextLang);
      return;
    }
    const res = await translateReport(reportId, nextLang);
    if (res.data) {
      setReportData(res.data);
      setSummaryAudioUrl(res.audioUrl ?? null);
      if (res.privacyMode) setPrivacyMode(res.privacyMode);
    }
    setLanguage(nextLang);
  };

  const handleReset = () => {
    audio.stop();
    setStage('upload');
    setReportId(null);
    setReportData(null);
    setSummaryAudioUrl(null);
    setPrivacyMode('standard');
    setUploadError(null);
    triggerPulse();
  };

  const handleOpenHistoryReport = async (targetReportId: string) => {
    audio.stop();
    setUploadError(null);
    try {
      const res = await getReport(targetReportId);
      if (res.ready && res.data) {
        setReportId(targetReportId);
        setReportData(res.data);
        setSummaryAudioUrl(res.audioUrl ?? null);
        setPrivacyMode(res.privacyMode ?? 'standard');
        if (res.language) setLanguage(res.language);
        setStage('report');
      }
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Unable to open saved report.');
    }
  };

  const handleLogout = async () => {
    await logoutUser();
    setUser(null);
    setHistoryOpen(false);
    handleReset();
  };

  const hasUrgentMarkers =
    reportData?.clinical_metrics?.some((m) => m.status?.toLowerCase() === 'red') ?? false;

  const coreMode: CoreMode = audio.isPlaying
    ? 'speaking'
    : stage === 'analyzing'
      ? 'analyzing'
      : stage === 'report' && hasUrgentMarkers
        ? 'alert'
        : 'idle';

  return (
    <div className="observatory-grid relative min-h-screen overflow-x-hidden bg-[#eef0f3] text-[#0b0c0e]">
      <BootPreloader />
      {/* Persistent 3D Ceramic & Cobalt Companion Stage */}
      <div
        className={`fixed right-0 top-0 z-0 transition-all duration-700 ${
          stage === 'report'
            ? audio.isPlaying
              ? 'pointer-events-none inset-y-0 w-full opacity-35 lg:w-1/2 lg:opacity-65'
              : 'pointer-events-none inset-y-0 w-full opacity-20 lg:w-1/2 lg:opacity-30'
            : stage === 'upload'
              ? 'pointer-events-none h-[420px] w-full opacity-40 lg:pointer-events-auto lg:inset-y-0 lg:h-auto lg:w-[48%] lg:opacity-100'
              : 'pointer-events-none inset-y-0 hidden w-full lg:block lg:w-[46%] lg:opacity-95'
        }`}
      >
        <BioAcousticStage
          mode={coreMode}
          audioLevel={audio.audioLevel}
          pulseKey={pulseKey}
          interactive={!user || stage === 'upload'}
        />
      </div>

      {/* Top Navigation */}
      <header className="relative z-10 mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <button
          type="button"
          onClick={handleReset}
          className="inline-flex items-center gap-3 text-left"
        >
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#1f2de6] text-white shadow-sm">
            <Stethoscope className="h-5 w-5" />
          </span>
          <span className="font-display text-2xl font-semibold tracking-[-0.035em] text-[#0b0c0e]">
            Medilo
          </span>
        </button>

        <div className="flex flex-wrap items-center gap-2.5 text-xs font-semibold text-[#5d6470]">
          {!isOnline && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#fde68a] bg-[#fffbeb] px-3 py-1.5 text-[#92400e] shadow-sm">
              <WifiOff className="h-3.5 w-3.5 text-[#d97706]" />
              {language === 'hi' ? 'ऑफ़लाइन कैश मोड' : 'Offline Mode'}
            </span>
          )}
          <span className="inline-flex items-center gap-2 rounded-full border border-[#d0d5dd] bg-white px-3.5 py-1.5 shadow-sm">
            <span
              className={`h-2 w-2 rounded-full ${
                coreMode === 'speaking'
                  ? 'animate-ping bg-[#059669]'
                  : coreMode === 'analyzing'
                    ? 'animate-pulse bg-[#1f2de6]'
                    : coreMode === 'alert'
                      ? 'bg-[#d97706]'
                      : 'bg-[#1f2de6]'
              }`}
            />
            {coreMode === 'speaking'
              ? `Murf (${language === 'hi' ? 'HI-IN' : 'EN-IN'})`
              : coreMode === 'analyzing'
                ? 'Scanning Biomarkers'
                : coreMode === 'alert'
                  ? 'Attention Required'
                  : 'Instrument Ready'}
            {audio.isPlaying && (
              <button
                type="button"
                onClick={audio.stop}
                className="ml-1 rounded-full bg-[#eef0f3] px-2 py-0.5 text-[11px] font-bold text-[#0b0c0e] hover:bg-[#dc2626] hover:text-white"
              >
                {language === 'hi' ? 'रोकें' : 'Stop'}
              </button>
            )}
          </span>

          {user && (
            <>
              <button
                type="button"
                onClick={() => setHistoryOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-full border border-[#1f2de6]/30 bg-white px-3.5 py-1.5 text-[#1f2de6] shadow-sm transition-colors hover:bg-[#eef2ff]"
              >
                <History className="h-3.5 w-3.5" />
                {language === 'hi' ? 'इतिहास' : 'History'}
              </button>
              <span className="hidden items-center gap-1.5 rounded-full border border-[#d0d5dd] bg-white px-3 py-1.5 text-[#0b0c0e] shadow-sm sm:inline-flex">
                <User className="h-3.5 w-3.5 text-[#1f2de6]" />
                {user.displayName}
              </span>
              <button
                type="button"
                onClick={handleLogout}
                title={language === 'hi' ? 'लॉग आउट' : 'Sign Out'}
                aria-label="Sign Out"
                className="inline-flex items-center gap-1 rounded-full border border-[#d0d5dd] bg-white px-3 py-1.5 text-[#5d6470] shadow-sm transition-colors hover:border-[#dc2626]/40 hover:text-[#dc2626]"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
      </header>

      {/* Main Stage */}
      <main className="relative z-10 px-6 pb-20 pt-6 sm:pt-10">
        <AnimatePresence mode="wait">
          {authChecked && !user && (
            <AuthView
              key="auth"
              language={language}
              onLanguageChange={setLanguage}
              onSuccess={(u) => {
                setUser(u);
                setStage('upload');
                triggerPulse();
              }}
            />
          )}

          {authChecked && user && stage === 'upload' && (
            <UploadView
              key="upload"
              language={language}
              onLanguageChange={setLanguage}
              onUpload={handleUpload}
              onLoadDemo={handleDemo}
              onPulse={triggerPulse}
              isUploading={isUploading}
              isLoadingDemo={isLoadingDemo}
              error={uploadError}
              audio={audio}
            />
          )}

          {authChecked && user && stage === 'analyzing' && (
            <AnalyzingView
              key="analyzing"
              reportId={reportId}
              uploadError={uploadError}
              language={language}
              onReady={handleReportReady}
              onReset={handleReset}
            />
          )}

          {authChecked && user && stage === 'report' && reportId && reportData && (
            <ReportView
              key="report"
              reportId={reportId}
              data={reportData}
              audioUrl={summaryAudioUrl}
              language={language}
              privacyMode={privacyMode}
              isSignedIn={Boolean(user)}
              onLanguageChange={handleReportLanguageChange}
              onReset={handleReset}
              audio={audio}
            />
          )}
        </AnimatePresence>
      </main>

      <HistorySheet
        open={historyOpen}
        user={user}
        language={language}
        onClose={() => setHistoryOpen(false)}
        onOpenReport={handleOpenHistoryReport}
      />
    </div>
  );
}

export default App;
