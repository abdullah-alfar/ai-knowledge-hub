import { afterEach, expect, it, vi } from "vitest";
import { api, display, indexedDocuments, post } from "./api";
afterEach(() => {
  sessionStorage.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("sends user authorization exclusively through Laravel", async () => {
  sessionStorage.setItem("hub.token", "user-token");
  const fetcher = vi.fn().mockResolvedValue(new Response('{"ok":true}'));
  vi.stubGlobal("fetch", fetcher);
  await post("/conversations", { title: "Hi" });
  const [url, options] = fetcher.mock.calls[0];
  expect(url).toBe("/api/conversations");
  expect(options.headers.get("Authorization")).toBe("Bearer user-token");
  expect(options.headers.get("Content-Type")).toBe("application/json");
});
it("expires a rejected session and emits the auth event", async () => {
  sessionStorage.setItem("hub.token", "expired");
  const expired = vi.fn();
  window.addEventListener("hub:expired", expired, { once: true });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response("{}", { status: 401 })),
  );
  await expect(api("/me")).rejects.toThrow("session has expired");
  expect(sessionStorage.getItem("hub.token")).toBeNull();
  expect(expired).toHaveBeenCalledOnce();
});
it("reports Laravel network failures", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  await expect(api("/settings")).rejects.toThrow("Cannot reach Laravel");
});
it("retrieves all authorized document pages", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(
      new Response(
        JSON.stringify({ data: [{ id: "a" }], meta: { last_page: 2 } }),
      ),
    )
    .mockResolvedValueOnce(
      new Response(
        JSON.stringify({ data: [{ id: "b" }], meta: { last_page: 2 } }),
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  expect(await indexedDocuments()).toEqual([{ id: "a" }, { id: "b" }]);
  expect(fetcher.mock.calls[1][0]).toBe("/api/documents?status=indexed&page=2");
});
it("distinguishes measured zero from unavailable metrics", () => {
  expect(display(null)).toBe("Unavailable");
  expect(display(undefined)).toBe("Unavailable");
  expect(display(0, " ms")).toBe("0 ms");
});

function pendingResponse(bodyOnly = false) {
  vi.stubGlobal(
    "fetch",
    vi.fn((_url, options) => {
      const pending = () =>
        new Promise((_resolve, reject) => {
          options.signal.addEventListener(
            "abort",
            () => reject(options.signal.reason),
            { once: true },
          );
        });
      return bodyOnly
        ? Promise.resolve({ status: 200, ok: true, json: pending })
        : pending();
    }),
  );
}
it("times out a stalled request without discarding the session", async () => {
  vi.useFakeTimers();
  sessionStorage.setItem("hub.token", "valid");
  pendingResponse();
  const result = expect(api("/me", { timeoutMs: 100 })).rejects.toThrow(
    "too long to respond",
  );
  await vi.advanceTimersByTimeAsync(100);
  await result;
  expect(sessionStorage.getItem("hub.token")).toBe("valid");
  expect(vi.getTimerCount()).toBe(0);
});
it("keeps the deadline active while reading the response body", async () => {
  vi.useFakeTimers();
  pendingResponse(true);
  const result = expect(api("/me", { timeoutMs: 100 })).rejects.toThrow(
    "too long to respond",
  );
  await vi.advanceTimersByTimeAsync(100);
  await result;
});
it("preserves caller cancellation instead of reporting a server failure", async () => {
  pendingResponse();
  const controller = new AbortController();
  const reason = new DOMException("Navigation cancelled", "AbortError");
  const result = expect(api("/me", { signal: controller.signal })).rejects.toBe(
    reason,
  );
  controller.abort(reason);
  await result;
});
it("removes the timeout after successful requests", async () => {
  vi.useFakeTimers();
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response('{"ok":true}')),
  );
  expect(await api("/me")).toEqual({ ok: true });
  expect(vi.getTimerCount()).toBe(0);
});
it("allows CPU generation more time than ordinary reads", async () => {
  vi.useFakeTimers();
  pendingResponse();
  const result = expect(
    post("/conversations/1/ask", { question: "Policy?" }),
  ).rejects.toThrow("too long to respond");
  await vi.advanceTimersByTimeAsync(30_000);
  expect(vi.getTimerCount()).toBe(1);
  await vi.advanceTimersByTimeAsync(270_000);
  await result;
});
