import type { Dispatch, SetStateAction } from "react";
import type { MemoryApiClient } from "../../shared/api/client";
import type { Language, Memory, SessionState } from "../../shared/api/types";
import { describeFailure } from "../../shared/i18n/serverText";

interface Args {
  session: SessionState | null;
  memoryApi: MemoryApiClient | null;
  setMemories: Dispatch<SetStateAction<Memory[]>>;
  language: Language;
}

/** The two ways an import adds to the supplier's memory; each returns the error message to show, or null. */
export function useMemoryActions({ session, memoryApi, setMemories, language }: Args) {
  /** Saves the note given with this file as a supplier note. */
  async function saveNote(): Promise<string | null> {
    const note = session?.note?.trim();
    if (!session || !memoryApi || !note) return null;
    try {
      const created = await memoryApi.createMemoryNote(note, session.supplier_name);
      setMemories((known) => known.some((item) => item.id === created.id) ? known : [...known, created]);
      return null;
    } catch (failure) {
      return describeFailure(failure, language);
    }
  }

  async function rememberSuggestion(questionId: string): Promise<string | null> {
    if (!session || !memoryApi) return null;
    try {
      const created = await memoryApi.rememberSuggestion(session.id, questionId);
      setMemories((known) => known.some((item) => item.id === created.id) ? known : [...known, created]);
      return null;
    } catch (failure) {
      return describeFailure(failure, language);
    }
  }

  return { saveNote, rememberSuggestion };
}
