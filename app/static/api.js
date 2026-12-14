import { state } from "./session.js?v=1";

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
  const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin", signal: opts.signal };
  if (opts.form) init.body = opts.form;
  else if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, init).catch((error) => {
    if (error instanceof TypeError) throw new ApiConnectionError(error.message, { cause: error });
    throw error;
  });
  if (res.status === 401 && !opts.allow401) {
    state.me = null;
    await expired();
    throw new ApiError("Please sign in again", res.status);
  }
  const data = await readApiResponse(res);
  if (!res.ok) {
    throw new ApiError(apiErrorDetail(data?.detail, res.statusText), res.status);
  }
  return data;
}
