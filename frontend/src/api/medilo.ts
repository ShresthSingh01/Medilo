import type {
  AuthResponse,
  AuthUser,
  FollowupResponse,
  HistoryItem,
  Language,
  RateLimitResponse,
  ReportResponse,
  StatusResponse,
  UploadResponse,
  VoiceResponse,
} from '../types/medilo';

const API_BASE = import.meta.env.VITE_API_URL ?? '/api';
const TOKEN_STORAGE_KEY = 'medilo_auth_token';

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage restriction errors
  }
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const token = getStoredToken();
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra;
}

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
    headers: authHeaders(),
    body: formData,
  });

  const data = await parseJson<UploadResponse>(res);
  if (!res.ok || data.error) {
    throw new Error(data.error || `Upload failed (${res.status})`);
  }
  return data;
}

export async function getReportStatus(reportId: string): Promise<StatusResponse> {
  const res = await fetch(`${API_BASE}/status/${encodeURIComponent(reportId)}`, {
    headers: authHeaders(),
  });
  const data = await parseJson<StatusResponse>(res);
  if (!res.ok || data.error) {
    throw new Error(data.error || `Status check failed (${res.status})`);
  }
  return data;
}

export async function getReport(reportId: string): Promise<ReportResponse> {
  const res = await fetch(`${API_BASE}/report/${encodeURIComponent(reportId)}`, {
    headers: authHeaders(),
  });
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
  language: Language,
  includeVoice = false
): Promise<FollowupResponse> {
  const res = await fetch(`${API_BASE}/ask-followup`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ reportId, question, language, includeVoice }),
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

export async function deleteReport(reportId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/report/${encodeURIComponent(reportId)}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!res.ok && res.status !== 404) {
    const data = await parseJson<{ error?: string }>(res);
    throw new Error(data.error || `Failed to delete report (${res.status})`);
  }
}

export async function loadDemoReport(language: Language): Promise<ReportResponse> {
  const res = await fetch(`${API_BASE}/demo-report`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ language }),
  });
  const data = await parseJson<ReportResponse>(res);
  if (!res.ok || data.error) {
    throw new Error(data.error || `Failed to load sample report (${res.status})`);
  }
  return data;
}

export async function translateReport(
  reportId: string,
  language: Language
): Promise<ReportResponse> {
  const res = await fetch(`${API_BASE}/translate-report`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ reportId, language }),
  });
  const data = await parseJson<ReportResponse>(res);
  if (!res.ok || data.error) {
    throw new Error(data.error || `Failed to translate report (${res.status})`);
  }
  return data;
}

export async function registerUser(
  username: string,
  password: string,
  displayName = ''
): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password, displayName }),
  });
  const data = await parseJson<AuthResponse>(res);
  if (!res.ok || data.error || !data.token) {
    throw new Error(data.error || `Registration failed (${res.status})`);
  }
  setStoredToken(data.token);
  return data;
}

export async function loginUser(username: string, password: string): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  const data = await parseJson<AuthResponse>(res);
  if (!res.ok || data.error || !data.token) {
    throw new Error(data.error || `Sign in failed (${res.status})`);
  }
  setStoredToken(data.token);
  return data;
}

export async function logoutUser(): Promise<void> {
  const token = getStoredToken();
  if (token) {
    await fetch(`${API_BASE}/auth/logout`, {
      method: 'POST',
      headers: authHeaders(),
    }).catch(() => {});
  }
  setStoredToken(null);
}

export async function getCurrentUser(): Promise<AuthUser | null> {
  if (!getStoredToken()) return null;
  const res = await fetch(`${API_BASE}/auth/me`, { headers: authHeaders() });
  if (!res.ok) {
    if (res.status === 401) setStoredToken(null);
    return null;
  }
  const data = await parseJson<{ user?: AuthUser }>(res);
  return data.user ?? null;
}

export async function getUserHistory(): Promise<HistoryItem[]> {
  const res = await fetch(`${API_BASE}/history`, { headers: authHeaders() });
  if (!res.ok) {
    throw new Error(`Failed to load history (${res.status})`);
  }
  const data = await parseJson<{ items?: HistoryItem[] }>(res);
  return data.items ?? [];
}
