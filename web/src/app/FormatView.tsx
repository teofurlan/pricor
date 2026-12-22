import { useEffect, useRef, type ReactNode } from "react";
import { useI18n } from "../shared/i18n";

/** The output format editor as a place of its own in the main area. */
export function FormatView({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const titleRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => { titleRef.current?.focus(); }, []);
  return (
    <main className="stage">
      <h1 ref={titleRef} tabIndex={-1} className="stage__title">{t("nav.format")}</h1>
      {children}
    </main>
  );
}
