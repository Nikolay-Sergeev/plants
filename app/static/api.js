import { state } from "./session.js?v=0.6.2";

let expired;

export function onSessionExpired(handler) { expired = handler; }

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export class ApiConnectionError extends Error {}

async function readApiResponse(response) {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function apiErrorDetail(detail, fallback) {
  if (!Array.isArray(detail)) return detail || fallback;
  return detail.map(({ msg }) => msg.replace(/^Value error, /, "")).join("; ");
}

export async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
  if (opts.form) init.body = opts.form;
  else if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const slow = opts.form || path === "/api/import" || path === "/api/export";
  const [res, data] = await request(path, init, opts, opts.timeout ?? (slow ? 120000 : 20000));
  if (res.status === 401 && !opts.allow401) {
    state.me = null;
    await expired();
    throw new ApiError("Please sign in again", res.status);
  }
  if (!res.ok) {
    throw new ApiError(apiErrorDetail(data?.detail, res.statusText), res.status);
  }
  return data;
}

async function request(path, init, opts, timeout) {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (opts.signal?.aborted) cancel();
  opts.signal?.addEventListener("abort", cancel, { once: true });

  const timer = setTimeout(cancel, timeout);

  try {
    const res = await fetch(path, { ...init, signal: controller.signal });
    return [res, await readApiResponse(res)];
  } catch (error) {
    if (opts.signal?.aborted) throw error;
    if (error instanceof TypeError || controller.signal.aborted) {
      const reason = controller.signal.aborted ? "Request timed out." : "Connection lost.";
      const next = init.method === "GET" ? "Try again." : "Check whether your change was saved before retrying.";
      throw new ApiConnectionError(reason + " " + next, { cause: error });
    }
    throw error;
  } finally {
    clearTimeout(timer);
    opts.signal?.removeEventListener("abort", cancel);
  }
}
