import { API_BASE_URL } from '../config/env_config';
import { session } from './session';

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export type Query = Record<string, string | number | boolean | null | undefined>;

interface ValidationIssue {
  loc?: (string | number)[];
  msg: string;
}

function buildUrl(path: string, query: Query = {}): string {
  const url = new URL(API_BASE_URL + path);
  for (const [key, value] of Object.entries(query)) {
    if (value !== null && value !== undefined && value !== '') url.searchParams.set(key, String(value));
  }
  return url.toString();
}

// Turns FastAPI / Shiprocket error details into one readable line.
function errorMessage(detail: unknown, status: number): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return (detail as ValidationIssue[])
      .map(({ loc = [], msg }) => {
        const field = loc.slice(1).join('.');
        const text = msg.replace(/^Value error, /, '');
        return field ? `${field}: ${text}` : text;
      })
      .join(' · ');
  }
  if (detail && typeof detail === 'object' && 'message' in detail) return String(detail.message);
  return `Request failed (HTTP ${status})`;
}

async function request<T>(method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE', path: string, query?: Query, body?: unknown): Promise<T> {
  let response: Response;
  try {
    const headers: Record<string, string> = {};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const token = session.token();
    if (token) headers.Authorization = `Bearer ${token}`;
    response = await fetch(buildUrl(path, query), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, `Cannot reach the backend at ${API_BASE_URL}. Is it running?`, null);
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail ?? data;
    // Twelve hours are over, or an owner switched this person off: back to the sign-in, whatever page this is.
    if (response.status === 401 && session.token()) session.end('You were signed out. Please sign in again.');
    throw new ApiError(response.status, errorMessage(detail, response.status), detail);
  }
  return data as T;
}

export const http = {
  get: <T>(path: string, query?: Query) => request<T>('GET', path, query),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, undefined, body),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, undefined, body),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, undefined, body),
  del: <T>(path: string) => request<T>('DELETE', path),
};
