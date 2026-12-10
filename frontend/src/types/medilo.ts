export type Language = 'en' | 'hi';

export type CoreMode = 'idle' | 'analyzing' | 'speaking' | 'alert';

export interface PatientInfo {
  name: string;
  age: string;
  gender: string;
  centre: string;
  date: string;
  report_no: string;
}

export interface ClinicalMetric {
  label: string;
  status: 'green' | 'yellow' | 'red' | string;
  value_badge: string;
  description: string;
}

export interface UrgentAction {
  title: string;
  description: string;
}

export interface ReportData {
  patient_info: PatientInfo;
  narrative_summary: string;
  clinical_metrics: ClinicalMetric[];
  urgent_action?: UrgentAction;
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
  error?: string;
}

export interface FollowupResponse {
  answer?: string;
  audioUrl?: string | null;
  voiceError?: string | null;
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
