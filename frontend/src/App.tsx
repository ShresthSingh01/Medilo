import { useCallback, useEffect, useState } from 'react';
import { AnimatePresence } from 'framer-motion';
import Lenis from 'lenis';
import { Stethoscope } from 'lucide-react';
import { getReport, uploadReport } from './api/medilo';
import { BioAcousticStage } from './components/BioAcousticStage';
import { useMurfAudio } from './hooks/useMurfAudio';
import type { CoreMode, Language, ReportData } from './types/medilo';
import { AnalyzingView } from './views/AnalyzingView';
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
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [pulseKey, setPulseKey] = useState(0);

  const audio = useMurfAudio();

  useEffect(() => {
    const lenis = new Lenis({
      duration: 1.1,
      smoothWheel: true,
    });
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

  const handleUpload = async (file: File, lang: Language) => {
    setUploadError(null);
    setIsUploading(true);
    try {
      const res = await uploadReport(file, lang);
      setReportId(res.reportId);
      setLanguage(lang);
      setStage('analyzing');
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Failed to upload report.');
    } finally {
      setIsUploading(false);
    }
  };

  const handleReportReady = useCallback(async () => {
    if (!reportId) return;
    try {
      const res = await getReport(reportId);
      if (res.ready && res.data) {
        setReportData(res.data);
        setSummaryAudioUrl(res.audioUrl ?? null);
        setStage('report');
      }
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Unable to load report.');
    }
  }, [reportId]);

  const handleReset = () => {
    audio.stop();
    setStage('upload');
    setReportId(null);
    setReportData(null);
    setSummaryAudioUrl(null);
    setUploadError(null);
    triggerPulse();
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
    <div className="observatory-grid relative min-h-screen overflow-x-hidden bg-[#05080F] text-[#F8FAFC]">
      {/* Persistent 3D Bio-Acoustic Stage (GLSL Caustics + DNA Helix + Acoustic Halo) */}
      <div
        className={`pointer-events-none fixed inset-y-0 right-0 z-0 transition-all duration-700 ${
          stage === 'report'
            ? 'w-full opacity-25 lg:w-1/2 lg:opacity-35'
            : 'hidden w-full lg:block lg:w-[46%] lg:opacity-95'
        }`}
      >
        <BioAcousticStage
          mode={coreMode}
          audioLevel={audio.audioLevel}
          pulseKey={pulseKey}
        />
      </div>

      {/* Top Navigation */}
      <header className="relative z-10 mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <button
          type="button"
          onClick={handleReset}
          className="inline-flex items-center gap-3 text-left"
        >
          <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#2DD4BF]/40 bg-[#2DD4BF]/15 text-[#2DD4BF]">
            <Stethoscope className="h-5 w-5" />
          </span>
          <span className="font-display text-xl font-bold tracking-tight text-[#F8FAFC]">
            Medilo
          </span>
        </button>

        <div className="flex items-center gap-3 text-xs font-medium text-[#94A3B8]">
          <span className="inline-flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-900/75 px-3.5 py-1.5">
            <span
              className={`h-2 w-2 rounded-full ${
                coreMode === 'speaking'
                  ? 'animate-ping bg-[#2DD4BF]'
                  : coreMode === 'analyzing'
                    ? 'animate-pulse bg-[#22D3EE]'
                    : coreMode === 'alert'
                      ? 'bg-[#F59E0B]'
                      : 'bg-[#34D399]'
              }`}
            />
            {coreMode === 'speaking'
              ? 'Murf AI Speaking'
              : coreMode === 'analyzing'
                ? 'Scanning Biomarkers'
                : coreMode === 'alert'
                  ? 'Attention Required'
                  : 'Observatory Ready'}
          </span>
        </div>
      </header>

      {/* Main Stage */}
      <main className="relative z-10 px-6 pb-20 pt-6 sm:pt-10">
        <AnimatePresence mode="wait">
          {stage === 'upload' && (
            <UploadView
              key="upload"
              language={language}
              onLanguageChange={setLanguage}
              onUpload={handleUpload}
              onPulse={triggerPulse}
              isUploading={isUploading}
              error={uploadError}
            />
          )}

          {stage === 'analyzing' && reportId && (
            <AnalyzingView
              key="analyzing"
              reportId={reportId}
              onReady={handleReportReady}
              onReset={handleReset}
            />
          )}

          {stage === 'report' && reportId && reportData && (
            <ReportView
              key="report"
              reportId={reportId}
              data={reportData}
              audioUrl={summaryAudioUrl}
              language={language}
              onReset={handleReset}
              audio={audio}
            />
          )}
        </AnimatePresence>
      </main>
    </div>
  );
}

export default App;
