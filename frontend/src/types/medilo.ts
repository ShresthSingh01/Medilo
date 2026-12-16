export type Language = 'en' | 'hi' | 'ta' | 'mr';

export const LANGUAGE_META: Record<
  Language,
  { label: string; nativeLabel: string; speechLocale: string; placeholder: string }
> = {
  en: {
    label: 'English',
    nativeLabel: 'English',
    speechLocale: 'en-IN',
    placeholder: 'Ask a follow-up question about your lab values...',
  },
  hi: {
    label: 'Hindi',
    nativeLabel: 'हिन्दी (Hindi)',
    speechLocale: 'hi-IN',
    placeholder: 'अपनी रिपोर्ट के बारे में कोई सवाल पूछें...',
  },
  ta: {
    label: 'Tamil',
    nativeLabel: 'தமிழ் (Tamil)',
    speechLocale: 'ta-IN',
    placeholder: 'உங்கள் ஆய்வறிக்கை பற்றி கேள்வி கேளுங்கள்...',
  },
  mr: {
    label: 'Marathi',
    nativeLabel: 'मराठी (Marathi)',
    speechLocale: 'mr-IN',
    placeholder: 'तुमच्या लॅब रिपोर्टबद्दल प्रश्न विचारा...',
  },
};

export type CoreMode = 'idle' | 'analyzing' | 'speaking' | 'alert';

export interface PatientInfo {
  name: string;
  age: string;
  gender: string;
  centre: string;
  date: string;
  report_no: string;
}

export type PrivacyMode = 'standard' | 'redacted' | 'local_only';

export interface ClinicalMetric {
  label: string;
  status: 'green' | 'yellow' | 'red' | string;
  value_badge: string;
  description: string;
  verified?: boolean;
  source_page?: number | null;
  source_snippet?: string | null;
  reference_range?: string | null;
  signal_reason?: string | null;
  senior_tip?: string | null;
  urgency_triggered?: boolean;
  urgency_threshold?: string | null;
}

export interface CriticalTriageMarker {
  label: string;
  value_badge: string;
  threshold: string;
}

export interface CriticalTriage {
  level: 'routine' | 'priority' | 'critical' | string;
  headline: string;
  guidance: string;
  triggered_markers: CriticalTriageMarker[];
}

export interface UrgentAction {
  title: string;
  description: string;
}

export interface ImagingFindings {
  modality: string;
  body_part: string;
  scan_quality: string;
  observations: string[];
  questions_for_doctor: string[];
  safety_note?: string;
  slices?: string[];
  slice_count?: number;
  pixel_spacing?: [number, number] | null;
}

export interface ReportData {
  report_type?: 'lab' | 'imaging';
  preview_data_url?: string | null;
  patient_info: PatientInfo;
  narrative_summary: string;
  clinical_metrics: ClinicalMetric[];
  imaging_findings?: ImagingFindings | null;
  urgent_action?: UrgentAction;
  critical_triage?: CriticalTriage;
  aiInsight?: string;
  keyFocus?: string;
}

export interface UploadResponse {
  reportId: string;
  status: string;
  error?: string;
}

export interface StatusResponse {
  ready: boolean;
  status: string;
  error?: string;
}

export interface ReportResponse {
  reportId: string;
  ready: boolean;
  status?: string;
  data?: ReportData;
  audioUrl?: string | null;
  language?: Language;
  privacyMode?: PrivacyMode;
  error?: string;
}

export interface EvidenceSource {
  page?: number | null;
  snippet: string;
  score?: number;
}

export interface FollowupEvidence {
  source_type: 'chunked_rag' | 'pageindex' | 'general_knowledge' | string;
  sources: EvidenceSource[];
  verified_metrics?: string[];
}

export interface FollowupResponse {
  answer?: string;
  audioUrl?: string | null;
  voiceError?: string | null;
  evidence?: FollowupEvidence;
  error?: string;
}

export interface VoiceResponse {
  audioUrl?: string | null;
  error?: string | null;
}

export interface RateLimitResponse {
  allowed: boolean;
  reason?: string;
  remaining_report?: number;
  remaining_global?: number;
  retry_after?: number;
}

export interface AuthUser {
  id: string;
  username: string;
  displayName: string;
}

export interface AuthResponse {
  token: string;
  user: AuthUser;
  error?: string;
}

export interface HistoryItem {
  reportId: string;
  patientName: string;
  filename: string;
  language: Language;
  createdAt: string;
  metricCount: number;
  urgentCount: number;
  attentionCount: number;
  normalCount: number;
  reportType?: 'lab' | 'imaging';
  privacyMode?: PrivacyMode;
}

export interface ReportSourcePage {
  page: number;
  lines: string[];
}

export interface ReportSourcesResponse {
  reportId: string;
  filename: string;
  pages: ReportSourcePage[];
}

export interface TrendPoint {
  reportId: string;
  filename: string;
  date: string;
  createdAt?: string | null;
  value: number;
  valueBadge: string;
  status: string;
}

export interface BiomarkerTrendSeries {
  marker: string;
  category: string;
  unit: string;
  normalRange?: string | null;
  normalMin?: number | null;
  normalMax?: number | null;
  latestValue: number;
  latestBadge: string;
  latestStatus: string;
  latestDelta?: number | null;
  trendDirection: 'up' | 'down' | 'stable';
  points: TrendPoint[];
}

export interface TrendsResponse {
  reportCount: number;
  series: BiomarkerTrendSeries[];
}

export interface CompareItem {
  marker: string;
  changeType: 'improved' | 'worsened' | 'unchanged' | 'new' | 'missing';
  currentValue?: string | null;
  previousValue?: string | null;
  currentStatus?: string | null;
  previousStatus?: string | null;
  delta?: number | null;
  unit?: string;
}

export interface CompareResponse {
  currentReportId: string;
  previousReportId: string;
  currentDate: string;
  previousDate: string;
  summary: string;
  improvedCount: number;
  worsenedCount: number;
  items: CompareItem[];
}
