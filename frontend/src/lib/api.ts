function normalizeApiBase(raw: string | undefined): string {
  const fallback = "http://localhost:8000";
  const value = (raw || fallback).trim().replace(/^["']|["']$/g, "");
  const markdownMatch = value.match(/\[[^\]]*\]\((https?:\/\/[^)\s]+)\)/);
  const cleanHost = (markdownMatch ? markdownMatch[1] : value).replace(/\/+$/, "");
  return cleanHost.endsWith("/api/v1") ? cleanHost : `${cleanHost}/api/v1`;
}

export const API_BASE = normalizeApiBase(process.env.NEXT_PUBLIC_API_URL);

function buildUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const cleanPath = normalizedPath.replace(/^\/api\/v1(?=\/|$)/, "");
  return `${API_BASE}${cleanPath}`;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("entc_tt_token");
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    localStorage.setItem("entc_tt_token", token);
  } else {
    localStorage.removeItem("entc_tt_token");
  }
}

export async function apiFetch<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(buildUrl(path), {
    ...options,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errJson = await res.json();
      if (typeof errJson.detail === "string") {
        message = errJson.detail;
      } else if (Array.isArray(errJson.detail)) {
        message = errJson.detail
          .map((item: { msg?: string }) => item.msg || JSON.stringify(item))
          .join("; ");
      } else if (errJson.detail?.conflicts) {
        message = `${errJson.detail.message}: ${errJson.detail.conflicts.join("; ")}`;
      } else if (errJson.detail) {
        message = JSON.stringify(errJson.detail);
      }
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(message);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  if (!text) {
    return undefined as T;
  }

  return JSON.parse(text) as T;
}

export async function downloadBinary(path: string, filename: string): Promise<void> {
  const token = getStoredToken();
  const res = await fetch(buildUrl(path), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    throw new Error(`Export download failed (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
