type Fetch = typeof fetch;

/**
 * How many times to ask while the server answers `loading`. The server holds each request for up
 * to `warm_up_timeout` (120 s), so this keeps a request open for about ten minutes at most.
 */
export const WARM_UP_ROUNDS = 5;

/**
 * Asks the server to load its models now (`POST /warm-up`). The open request is what keeps the
 * server's CPU while they load: Cloud Run only allocates CPU while a request is in flight, and
 * the server gives up waiting after a while, so the request is sent again while the answer is
 * still `loading`. Best effort: resolves whatever happens, never rejects.
 *
 * Kept apart from `createApiClient` so the landing page can warm the server without loading the
 * whole client; `keepalive` lets the request outlive a quick click into the app.
 */
export async function requestWarmUp(
  fetchImpl: Fetch = (...args) => fetch(...args),
  baseUrl = "",
  { keepalive = false }: { keepalive?: boolean } = {},
): Promise<void> {
  const init: RequestInit = keepalive ? { method: "POST", keepalive: true } : { method: "POST" };
  for (let round = 0; round < WARM_UP_ROUNDS; round += 1) {
    if (!(await stillLoading(fetchImpl, `${baseUrl}/warm-up`, init))) return;
  }
}

async function stillLoading(fetchImpl: Fetch, url: string, init: RequestInit): Promise<boolean> {
  try {
    const response = await fetchImpl(url, init);
    if (!response.ok) return false;
    const body: unknown = await response.json();
    return (body as { models?: unknown } | null)?.models === "loading";
  } catch {
    // The page works the same without it.
    return false;
  }
}
