const API_BASE = '/api/v1';

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { json?: unknown } = {},
): Promise<T> {
  const { json, headers, ...rest } = options;
  const finalHeaders = new Headers(headers);
  if (json !== undefined) {
    finalHeaders.set('Content-Type', 'application/json');
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: finalHeaders,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });

  if (!response.ok) {
    let msg = `HTTP ${response.status}`;
    let code: string | undefined;
    try {
      const payload = (await response.json()) as { error?: string; detail?: string; code?: string };
      msg = payload.error || payload.detail || msg;
      code = payload.code;
    } catch {
      // ignore parse failure
    }
    throw new ApiError(msg, response.status, code);
  }

  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return (await response.json()) as T;
  }
  return (await response.text()) as unknown as T;
}

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}
