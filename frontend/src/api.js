async function request(path, options) {
  const response = await fetch(`/api${path}`, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data.detail === "string"
      ? data.detail
      : data.detail?.map((issue) => issue.msg).join(" ");
    throw new Error(message || "The service could not complete the request.");
  }
  return data;
}

function send(path, method, body) {
  return request(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const startRun = (payload) => send("/runs", "POST", payload);
export const loadRun = (id, signal) => request(`/runs/${id}`, { signal });
export const resumeRun = (id, payload) => send(`/runs/${id}/resume`, "POST", payload);
export const retryRun = (id) => send(`/runs/${id}/retry`, "POST");
export const loadPreferences = (signal) => request("/preferences", { signal });
export const savePreferences = (payload) => send("/preferences", "PUT", payload);
export const downloadUrl = (id, extension) => `/api/runs/${id}/brief/${extension}`;
