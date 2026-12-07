import type { Memory } from "../../shared/api/types";
import { useI18n } from "../../shared/i18n";

/** Long enough for a sentence or two; the rest stays in the note itself. */
const NOTE_PREVIEW_CHARS = 160;

function preview(note: string): string {
  const flat = note.replace(/\s+/g, " ").trim();
  return flat.length > NOTE_PREVIEW_CHARS ? `${flat.slice(0, NOTE_PREVIEW_CHARS).trimEnd()}…` : flat;
}

/** What the suggestion rested on: the saved notes it used and, when it cited it, the note given with this file. */
export function MemoryCitation({ memoryIds, memories, note, citesNote = false }: { memoryIds?: string[]; memories: Memory[]; note?: string | null; citesNote?: boolean }) {
  const { t } = useI18n();
  const byId = new Map(memories.map((memory) => [memory.id, memory.text]));
  const showNote = citesNote && Boolean(note?.trim());
  if (!memoryIds?.length && !showNote) return null;
  return (
    <>
      {showNote && (
        <aside className="memory-citation">
          <strong>{t("memory.citation.note")}</strong>
          <q className="memory-citation__note">{preview(note as string)}</q>
        </aside>
      )}
      {memoryIds?.length ? (
        <aside className="memory-citation">
          <strong>{t("memory.citation")}</strong>
          <ul>
            {memoryIds.map((id) => <li key={id}>{byId.get(id) ?? t("memory.deleted")}</li>)}
          </ul>
        </aside>
      ) : null}
    </>
  );
}
