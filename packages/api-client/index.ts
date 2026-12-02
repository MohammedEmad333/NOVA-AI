export function api(path: string, method: "DELETE"): Promise<void>;
export function api<T>(
  path: string,
  method?: string,
  data?: unknown,
): Promise<T>;
export async function api<T>(
  path: string,
  method = "GET",
  data?: unknown,
): Promise<T | void> {
  const response = await fetch("/api/" + path, {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: { "Content-Type": "application/json", "X-Nova-Request": "1" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(
      typeof error.detail === "string" ? error.detail : "service_unavailable",
    );
  }
  return response.status === 204 ? undefined : await response.json();
}
