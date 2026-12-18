// All network access lives here. The API URL is configurable and is NOT a secret.
export const API_URL = (import.meta.env?.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
const TIMEOUT_MS = 75000;

export class ApiError extends Error {
  constructor(code, message, status = 0) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request(path, { method = 'GET', body, signal } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort('timeout'), TIMEOUT_MS);
  if (signal) signal.addEventListener('abort', () => controller.abort('cancelled'), { once: true });
  try {
    const res = await fetch(`${API_URL}${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    let data = null;
    try {
      data = await res.json();
    } catch {
      /* non-JSON body */
    }
    if (!res.ok) {
      const d = data?.detail;
      throw new ApiError(d?.code || `http_${res.status}`, d?.message || '', res.status);
    }
    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (controller.signal.reason === 'cancelled') throw new ApiError('cancelled', '');
    if (controller.signal.reason === 'timeout') throw new ApiError('timeout', '');
    throw new ApiError('network', '');
  } finally {
    clearTimeout(timer);
  }
}

export const getHealth = () => request('/api/health');
export const getResources = () => request('/api/resources');
export const sendChat = ({ message, history, language, signal }) =>
  request('/api/chat', { method: 'POST', body: { message, history, language }, signal });
