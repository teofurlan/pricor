import { useI18n } from "../shared/i18n";
import { useGoogleButton } from "../shared/lib/useGoogleButton";
import { Button } from "../shared/ui/atoms/Button";

export interface WorkspacePanelProps {
  googleClientId?: string | null;
  busy?: boolean;
  onGoogleCredential?: (credential: string) => void | Promise<void>;
}

/** Offers a visitor without an account to sign in with Google; without Google auth configured it is not shown. */
export function WorkspacePanel({ googleClientId = null, busy = false, onGoogleCredential }: WorkspacePanelProps) {
  const { t } = useI18n();
  const { gisButtonRef, gisRendered, startGoogleSignIn } = useGoogleButton({
    googleClientId,
    enabled: onGoogleCredential !== undefined,
    onCredential: onGoogleCredential,
  });

  if (!googleClientId || !onGoogleCredential) return null;

  return (
    <section className="workspace" aria-label={t("workspace.title")}>
      <p className="workspace__body">{t("workspace.body")}</p>
      <div className="workspace__actions">
        <div ref={gisButtonRef} className="workspace__gis-slot" />
        {!gisRendered && (
          <Button variant="quiet" disabled={busy} onClick={startGoogleSignIn}>
            {t("workspace.google.signIn")}
          </Button>
        )}
      </div>
    </section>
  );
}
