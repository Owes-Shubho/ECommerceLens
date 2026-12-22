/**
 * Calls to the analytics service (Flask). In development Vite forwards /flask/* to
 * http://localhost:5001 (vite.config.ts); set VITE_ANALYTICS_URL for a deployed service.
 */
export const FLASK = import.meta.env.VITE_ANALYTICS_URL ?? "/flask";

export class FlaskError extends Error {
  constructor(message: string, readonly offline = false) {
    super(message);
  }
}

/** Fetch `path` from Flask and return the `data` field of its JSON envelope. */
export async function flask<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${FLASK}${path}`, init);
  } catch {
    throw new FlaskError("The analytics service is not reachable. Start it with python app.py in analytics-service.", true);
  }
  const body = await res.json().catch(() => null);
  if (!body) throw new FlaskError("The analytics service is not running on port 5001. Start it with python app.py in analytics-service.", true);
  if (!res.ok) throw new FlaskError(body.error?.message ?? `Request failed (HTTP ${res.status})`);
  return body.data as T;
}
