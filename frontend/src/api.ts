import type { Page, Document } from "./types";
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export function token() {
  return sessionStorage.getItem("hub.token");
}
export function expireSession() {
  sessionStorage.removeItem("hub.token");
  window.dispatchEvent(new Event("hub:expired"));
}
export async function api<T>(
  path: string,
  options: RequestInit & { timeoutMs?: number } = {},
): Promise<T> {
  const { timeoutMs = 30_000, signal, ...request } = options;
  const headers = new Headers(request.headers);
  headers.set("Accept", "application/json");
  if (token()) headers.set("Authorization", `Bearer ${token()}`);
  if (request.body && !(request.body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const controller = new AbortController();
  const cancel = () => controller.abort(signal?.reason);
  signal?.addEventListener("abort", cancel, { once: true });
  if (signal?.aborted) cancel();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  try {
    const res = await fetch(`/api${path}`, {
      ...request,
      headers,
      signal: controller.signal,
    });
    if (res.status === 401) {
      expireSession();
      throw new ApiError(
        401,
        "Your session has expired. Please sign in again.",
      );
    }
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      if (controller.signal.aborted) throw controller.signal.reason;
      throw new ApiError(
        res.status,
        body?.message || `Request failed (${res.status}).`,
      );
    }
    return res.status === 204 ? (undefined as T) : await res.json();
  } catch (error) {
    if (timedOut) {
      throw new ApiError(
        0,
        "Laravel took too long to respond. Check the API service and try again. " +
          "If you submitted a change, check its status before resubmitting.",
      );
    }
    if (signal?.aborted) throw signal.reason;
    if (error instanceof ApiError) throw error;
    throw new ApiError(
      0,
      "Cannot reach Laravel. Check that the API is running.",
    );
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}
// CPU generation can take longer than ordinary reads. Never retry writes automatically.
export const post = <T>(path: string, body: unknown = {}) =>
  api<T>(path, {
    method: "POST",
    body: JSON.stringify(body),
    timeoutMs: 300_000,
  });
export async function indexedDocuments(): Promise<Document[]> {
  let page = 1;
  const docs: Document[] = [];
  for (;;) {
    const r = await api<Page<Document>>(
      `/documents?status=indexed&page=${page}`,
    );
    docs.push(...r.data);
    if (page >= (r.meta?.last_page ?? 1)) return docs;
    page++;
  }
}
export function upload(
  file: File,
  onProgress: (n: number) => void,
): Promise<{ data: Document }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/documents");
    xhr.setRequestHeader("Accept", "application/json");
    if (token()) xhr.setRequestHeader("Authorization", `Bearer ${token()}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable)
        onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onerror = () =>
      reject(new ApiError(0, "Upload failed. Check your connection."));
    xhr.onload = () => {
      if (xhr.status === 401) expireSession();
      let data;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        reject(new ApiError(xhr.status, "Invalid upload response."));
        return;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new ApiError(xhr.status, data.message || "Upload failed."));
    };
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}
export async function download(doc: Document) {
  const r = await fetch(`/api/documents/${doc.id}/download`, {
    headers: { Accept: "application/json", Authorization: `Bearer ${token()}` },
  });
  if (r.status === 401) expireSession();
  if (!r.ok) throw new Error("Unable to download this document.");
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = doc.original_filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function display(value: number | null | undefined, unit = "") {
  return value == null
    ? "Unavailable"
    : `${new Intl.NumberFormat("en", { maximumFractionDigits: 1 }).format(value)}${unit}`;
}
