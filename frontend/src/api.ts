import type { LoanConfig, SimulationResult, ValidateResult } from './types';

const BASE = (import.meta.env.VITE_API_URL as string | undefined || 'http://localhost:8000')
  .replace(/\/+$/, '');

export const API_BASE = BASE;
export const BACKEND_HINT =
  'Could not reach the backend. Make sure it is running: from the backend/ folder run ' +
  '`uvicorn app.main:app --reload --port 8000`, then try again.';

export class ApiError extends Error {
  unreachable: boolean;
  constructor(message: string, unreachable = false) {
    super(message);
    this.unreachable = unreachable;
  }
}

function detailToMessage(detail: unknown, status: number): string {
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((d) => {
      if (typeof d === 'string') return d;
      if (d && typeof d === 'object') {
        const o = d as Record<string, unknown>;
        const loc = Array.isArray(o.loc) ? o.loc.join('.') : '';
        const msg = typeof o.msg === 'string' ? o.msg : JSON.stringify(d);
        return loc ? `${loc}: ${msg}` : msg;
      }
      return String(d);
    });
    if (parts.length) return parts.join('; ');
  }
  if (detail && typeof detail === 'object') {
    const o = detail as Record<string, unknown>;
    if (Array.isArray(o.errors) && o.errors.length) return o.errors.join('; ');
    if (typeof o.message === 'string') return o.message;
    return JSON.stringify(detail);
  }
  return `Request failed (HTTP ${status}).`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...init,
    });
  } catch {
    throw new ApiError(BACKEND_HINT, true);
  }
  if (!res.ok) {
    let detail: unknown;
    try {
      const body = await res.json();
      detail = (body as Record<string, unknown>)?.detail ?? body;
    } catch {
      detail = undefined;
    }
    throw new ApiError(detailToMessage(detail, res.status));
  }
  return (await res.json()) as T;
}

export function simulate(config: LoanConfig): Promise<SimulationResult> {
  return request<SimulationResult>('/api/loan/simulate', {
    method: 'POST', body: JSON.stringify(config),
  });
}

export function validate(config: LoanConfig): Promise<ValidateResult> {
  return request<ValidateResult>('/api/loan/validate', {
    method: 'POST', body: JSON.stringify(config),
  });
}

export async function exportScenario(
  config: LoanConfig, format: 'csv' | 'xlsx' | 'pdf',
): Promise<void> {
  const created = await request<{ id: string; result: SimulationResult }>(
    '/api/loan/scenarios', { method: 'POST', body: JSON.stringify(config) },
  );
  let res: Response;
  try {
    res = await fetch(
      `${BASE}/api/loan/scenarios/${encodeURIComponent(created.id)}/export?format=${format}`,
    );
  } catch {
    throw new ApiError(BACKEND_HINT, true);
  }
  if (!res.ok) {
    let detail: unknown;
    try {
      const body = await res.json();
      detail = (body as Record<string, unknown>)?.detail ?? body;
    } catch { detail = undefined; }
    throw new ApiError(detailToMessage(detail, res.status));
  }
  const blob = await res.blob();
  const disposition = res.headers.get('content-disposition') || '';
  const match = /filename="?([^";]+)"?/.exec(disposition);
  const filename = match ? match[1] : `loan-simulation.${format}`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
