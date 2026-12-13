async function request(path, options) {
  const response = await fetch(`/api/runs${path}`, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data.detail === "string"
      ? data.detail
      : data.detail?.map((issue) => issue.msg).join(" ");
    throw new Error(message || "The service could not complete the request.");
  }
  return data;
}

function post(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const startRun = (payload) => post("", payload);
export const loadRun = (id, signal) => request(`/${id}`, { signal });
export const resumeRun = (id, payload) => post(`/${id}/resume`, payload);
export const retryRun = (id) => post(`/${id}/retry`);
export const downloadUrl = (id, extension) => `/api/runs/${id}/brief/${extension}`;
