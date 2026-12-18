export interface User {
  id: string;
  email: string;
  full_name: string | null;
  phone: string | null;
  portfolio_url: string | null;
  github_url: string | null;
  linkedin_url: string | null;
  resume_filename: string | null;
  smtp_host: string | null;
  smtp_port: number | null;
  smtp_email: string | null;
  has_smtp_password?: boolean;
  daily_limit: number | null;
  min_delay_seconds: number | null;
  max_delay_seconds: number | null;
  job_portals: string | null;
  discovery_roles?: string | null;
  discovery_cities?: string | null;
  discovery_target_leads?: number | null;
}

export interface Lead {
  id: string;
  company_name: string;
  company_domain: string;
  city: string | null;
  email: string;
  verification_status: string;
  confidence_score: number;
  role_title: string;
  source_url: string | null;
  mail_status: string;
  mail_sent_at: string | null;
  status_reason?: string | null;
}

export interface EmailTemplate {
  id: string;
  name: string;
  subject_template: string;
  body_html: string;
  is_default: boolean;
}

export interface ImportLeadsResponse {
  imported_count: number;
  skipped_existing_count: number;
  invalid_count: number;
  total_rows: number;
  message: string;
}

export interface CronWorkerStatus {
  worker_name: string;
  worker_id?: string | null;
  status: 'RUNNING' | 'IDLE' | 'OFFLINE' | string;
  interval_seconds: number;
  max_batch_per_tick: number;
  last_started_at?: string | null;
  last_finished_at?: string | null;
  next_run_at?: string | null;
  idle_seconds?: number | null;
  next_run_in_seconds?: number | null;
  last_sent_count: number;
  last_failed_count: number;
  active_users_count: number;
  updated_at?: string | null;
}

export interface OutreachStatus {
  pending_inbox: number;
  pending: number;
  locked: number;
  sent: number;
  dead: number;
  cancelled: number;
  daily_sent: number;
  daily_limit: number;
  min_delay_seconds?: number;
  max_delay_seconds?: number;
  next_retry_at?: string | null;
  cooldown_until?: string | null;
  circuit_breaker_reason?: string | null;
  cron?: CronWorkerStatus | null;
}

const TOKEN_KEY = 'tjob_token';

export function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (typeof window === 'undefined') return;
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  if (!(init.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  const res = await fetch(`/backend${path}`, { ...init, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    let message = `Request failed (${res.status})`;
    if (typeof err.detail === 'string' && err.detail) {
      message = err.detail;
    } else if (Array.isArray(err.detail) && err.detail.length > 0) {
      message = err.detail
        .map((d: { loc?: (string | number)[]; msg?: string }) => {
          const field = d.loc && d.loc.length > 0 ? String(d.loc[d.loc.length - 1]) : 'field';
          return `${field}: ${d.msg || 'Invalid value'}`;
        })
        .join('; ');
    }
    throw new Error(message);
  }
  return res.json();
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  register: (email: string, password: string, full_name?: string) =>
    request<{ access_token: string; user: User }>('/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, full_name }),
    }),
  me: () => request<User>('/auth/me'),
  getSmtpPassword: () => request<{ smtp_password: string }>('/auth/smtp-password'),
  updateProfile: (payload: Record<string, unknown>) =>
    request<User>('/auth/profile', { method: 'PUT', body: JSON.stringify(payload) }),
  uploadResume: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<User>('/auth/resume', { method: 'POST', body: fd });
  },
  resumeRagStatus: () =>
    request<{ chunks_count: number; ai_configured: boolean; has_resume: boolean }>('/auth/resume/rag-status'),
  reindexResume: () =>
    request<{ chunks_count: number; ai_configured: boolean }>('/auth/resume/reindex', { method: 'POST' }),
  resumeDownloadUrl: () => '/backend/auth/resume/download',
  listLeads: (params: {
    q?: string;
    city?: string;
    status?: string;
    verification_status?: string;
    page?: number;
    page_size?: number;
    sort_by?: string;
    sort_order?: 'asc' | 'desc';
  }) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set('q', params.q);
    if (params.city) qs.set('city', params.city);
    if (params.status && params.status !== 'ALL') qs.set('status', params.status);
    if (params.verification_status && params.verification_status !== 'ALL') {
      qs.set('verification_status', params.verification_status);
    }
    qs.set('page', String(params.page || 1));
    qs.set('page_size', String(params.page_size || 25));
    if (params.sort_by) qs.set('sort_by', params.sort_by);
    if (params.sort_order) qs.set('sort_order', params.sort_order);
    return request<{ total: number; total_pages: number; leads: Lead[] }>(`/scraper/leads?${qs}`);
  },
  suppressLead: (id: string) =>
    request<{ suppressed: string }>(`/scraper/leads/${id}/suppress`, { method: 'POST' }),
  findLeads: (payload: { roles: string[]; cities: string[]; days_old: number; target_leads: number; use_ai?: boolean }) =>
    request<{ message: string }>('/scraper/find-leads', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  crawlerStatus: () =>
    request<{ is_running: boolean; last_status?: string; scraped_leads?: number }>('/scraper/status'),
  cancelCrawler: () =>
    request<{ success: boolean; is_running: boolean }>('/scraper/cancel', { method: 'POST' }),
  listTemplates: () =>
    request<{ templates: EmailTemplate[]; total: number }>('/templates'),
  createTemplate: (payload: { name: string; subject_template: string; body_html: string; is_default?: boolean }) =>
    request<EmailTemplate>('/templates', { method: 'POST', body: JSON.stringify(payload) }),
  updateTemplate: (id: string, payload: { subject_template?: string; body_html?: string; is_default?: boolean }) =>
    request<EmailTemplate>(`/templates/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  previewEmail: (payload: { custom_subject: string; custom_body_html: string; company_name: string; role_title: string; city: string }) =>
    request<{ subject: string; html: string }>('/outreach/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  tailorEmail: (payload: { company_name: string; role_title: string; city: string; current_body_html?: string }) =>
    request<{ body_html: string; chunks_used: number }>('/outreach/tailor', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  sendOutreach: (payload: { custom_subject: string; custom_body_html: string; daily_limit: number; min_delay_seconds: number; max_delay_seconds: number }) =>
    request<{ message: string }>('/outreach/send', { method: 'POST', body: JSON.stringify(payload) }),
  outreachStatus: () => request<OutreachStatus>('/outreach/status'),
  cancelOutreach: () =>
    request<{ cancelled_count: number; message: string }>('/outreach/cancel', { method: 'POST' }),
  syncBounces: () =>
    request<{ bounced_addresses_found: number; bounced_emails: string[] }>('/outreach/sync-bounces', { method: 'POST' }),
  importExcel: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<ImportLeadsResponse>('/scraper/import-excel', { method: 'POST', body: fd });
  },
  seedLeads: (leads: Array<{ company_name: string; email: string; role_title?: string; city?: string }>) =>
    request<ImportLeadsResponse>('/scraper/seed-leads', {
      method: 'POST',
      body: JSON.stringify({ leads }),
    }),
  exportCsvUrl: () => '/backend/scraper/leads/export',
};
