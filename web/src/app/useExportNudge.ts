import { useRef, useState } from "react";
import { dismissExportSignInNudge, isExportSignInNudgeDismissed } from "../lib/signInNudge";

/** The one-time "sign in to keep your files" nudge after an anonymous export; scoped so a stale trigger cannot show it. */
export function useExportNudge(anonymousHosted: boolean) {
  const anonymousHostedRef = useRef(anonymousHosted);
  anonymousHostedRef.current = anonymousHosted;
  const [visible, setVisible] = useState(false);
  const consumedRef = useRef(false);
  const scopeRef = useRef(0);
  const hide = () => {
    scopeRef.current += 1;
    setVisible(false);
  };
  const trigger = (expectedScope?: number) => {
    if (expectedScope !== undefined && scopeRef.current !== expectedScope) return;
    if (!anonymousHostedRef.current || consumedRef.current || isExportSignInNudgeDismissed()) return;
    consumedRef.current = true;
    dismissExportSignInNudge();
    setVisible(true);
  };
  const dismiss = () => {
    consumedRef.current = true;
    dismissExportSignInNudge();
    setVisible(false);
  };
  return { visible, scopeRef, hide, trigger, dismiss };
}
