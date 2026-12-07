import type { SessionState } from "../../shared/api/types";
import { HeaderChoice } from "./HeaderChoice";

interface Props {
  session: SessionState;
  busy: boolean;
  onChoose: (row: number | null) => void;
}

/** The header step: which row holds the column names. */
export function HeaderStep({ session, busy, onChoose }: Props) {
  return <HeaderChoice candidates={session.header.candidates} busy={busy} onChoose={onChoose} />;
}
