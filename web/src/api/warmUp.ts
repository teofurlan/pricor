type Fetch = typeof fetch;

/**
 * Asks the server to load its models now (`POST /warm-up`). The open request is what keeps the
 * server's CPU while they load. Best effort: resolves whatever happens, never rejects.
 *
 * Kept apart from `createApiClient` so the landing page can warm the server without loading the
 * whole client; `keepalive` lets the request outlive a quick click into the app.
 */
export async function requestWarmUp(
  fetchImpl: Fetch = (...args) => fetch(...args),
  baseUrl = "",
  { keepalive = false }: { keepalive?: boolean } = {},
): Promise<void> {
  try {
    await fetchImpl(`${baseUrl}/warm-up`, keepalive ? { method: "POST", keepalive: true } : { method: "POST" });
  } catch {
    // The page works the same without it.
  }
}
