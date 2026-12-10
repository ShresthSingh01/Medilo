import type {
  FollowupResponse,
  Language,
  RateLimitResponse,
  ReportResponse,
  StatusResponse,
  UploadResponse,
  VoiceResponse,
} from '../types/medilo';

const API_BASE = import.meta.env.VITE_API_URL ?? '/api';

async function parseJson<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => ({}));
  return data as T;
}

export async function uploadReport(file: File, language: Language): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('language', language);

  const res = await fetch(`${API_BASE}/upload`, {
    method: 'POST',
    body: formData,
  });

  const data = await parseJson<UploadResponse>(res);
  if (!res.ok || data.error) {
    throw new Error(data.error || `Upload failed (${res.status})`);
  }
  return data;
}

export async function getReportStatus(reportId: string): Promise<StatusResponse> {
  const res = await fetch(`${API_BASE}/status/${encodeURIComponent(reportId)}`);
  const data = await parseJson<StatusResponse>(res);
  if (!res.ok || data.error) {
    throw new Error(data.error || `Status check failed (${res.status})`);
  }
  return data;
}

export async function getReport(reportId: string): Promise<ReportResponse> {
  const res = await fetch(`${API_BASE}/report/${encodeURIComponent(reportId)}`);
  const data = await parseJson<ReportResponse>(res);
  if (!res.ok && res.status !== 202) {
    throw new Error(data.error || `Failed to load report (${res.status})`);
  }
  return data;
}

export async function checkRateLimit(reportId: string, question: string): Promise<RateLimitResponse> {
  const res = await fetch(`${API_BASE}/check-rate-limit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reportId, question }),
  });
  return parseJson<RateLimitResponse>(res);
}

export async function askFollowup(
  reportId: string,
  question: string,
  language: Language
): Promise<FollowupResponse> {
  const res = await fetch(`${API_BASE}/ask-followup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reportId, question, language }),
  });
  return parseJson<FollowupResponse>(res);
}

export async function generateVoice(text: string, language: Language): Promise<VoiceResponse> {
  const res = await fetch(`${API_BASE}/generate-voice`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, language }),
  });
  return parseJson<VoiceResponse>(res);
}
