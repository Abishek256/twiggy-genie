const BASE = import.meta.env.VITE_API_URL || "";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function describe(body, status) {
  if (body?.message) return body.message;
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail))
    return body.detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join("; ");
  return `Request failed (${status})`;
}

async function send(path, { token, method = "GET", body } = {}) {
  let response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers: {
        ...(body && { "Content-Type": "application/json" }),
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Is the backend running?");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(response.status, describe(data, response.status));
  }
  return response;
}

export async function request(path, options) {
  const response = await send(path, options);
  return response.status === 204 ? null : response.json();
}

/** One chat turn. Calls onEvent for each server-sent event as it arrives. */
export async function streamChat(token, body, onEvent) {
  const response = await send("/api/chat/stream", { token, method: "POST", body });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop();
    for (const chunk of chunks) {
      if (!chunk.startsWith("data: ")) continue;
      const event = JSON.parse(chunk.slice(6));
      finished ||= event.type === "final" || event.type === "error";
      onEvent(event);
    }
  }
  if (!finished)
    throw new ApiError(0, "The connection dropped. Check your orders before trying again.");
}
