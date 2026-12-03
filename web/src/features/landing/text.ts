import { es } from "../../i18n/es";
import type { TextKey } from "../../i18n/en";
import { interpolate, type Params } from "../../i18n";

/** Landing copy, resolved at build time. The app is Spanish only for now (see `detectLanguage`). */
export function t(key: TextKey, params?: Params): string {
  return interpolate(es[key], params);
}
