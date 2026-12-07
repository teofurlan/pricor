import { es } from "./es";
import type { TextKey } from "./en";
import { interpolate, type Params } from "./index";

/** Static build-time Spanish copy for Astro pages. */
export function tStatic(key: TextKey, params?: Params): string {
  return interpolate(es[key], params);
}
