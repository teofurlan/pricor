import { useCallback, useState } from "react";
import type { Memory } from "../shared/api/types";

/** Which side drawer is open (only one at a time), plus the notes the memory drawer reports. */
export function useDrawers() {
  const [memories, setMemories] = useState<Memory[]>([]);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [formatOpen, setFormatOpen] = useState(false);
  // The assistant inside the questions step; the global one is a drawer of the shell.
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [globalAssistantOpen, setGlobalAssistantOpen] = useState(false);
  const [highlightedMemoryId, setHighlightedMemoryId] = useState<string | null>(null);
  const openFormatDrawer = () => { setMemoryOpen(false); setAssistantOpen(false); setGlobalAssistantOpen(false); setFormatOpen(true); };
  const openNotesDrawer = () => { setFormatOpen(false); setAssistantOpen(false); setGlobalAssistantOpen(false); setHighlightedMemoryId(null); setMemoryOpen(true); };
  const toggleGlobalAssistantDrawer = () => {
    setGlobalAssistantOpen((currentlyOpen) => {
      if (!currentlyOpen) {
        setFormatOpen(false);
        setMemoryOpen(false);
        setAssistantOpen(false);
      }
      return !currentlyOpen;
    });
  };
  const handleAssistantOpenChange = useCallback((next: boolean) => {
    if (next) {
      setFormatOpen(false);
      setMemoryOpen(false);
      setGlobalAssistantOpen(false);
    }
    setAssistantOpen(next);
  }, []);
  return {
    memories, setMemories, memoryOpen, setMemoryOpen, formatOpen, setFormatOpen,
    assistantOpen, setAssistantOpen, globalAssistantOpen, setGlobalAssistantOpen,
    highlightedMemoryId, setHighlightedMemoryId,
    openFormatDrawer, openNotesDrawer, toggleGlobalAssistantDrawer, handleAssistantOpenChange,
  };
}

/** The sidebar's collapsed state, remembered across visits when storage allows. */
export function useSidebarCollapsed() {
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try { return localStorage.getItem("pricor.sidebarCollapsed") === "1"; } catch { return false; }
  });
  const toggle = () => setCollapsed((prev) => {
    const next = !prev;
    try { localStorage.setItem("pricor.sidebarCollapsed", next ? "1" : "0"); } catch { /* ignore */ }
    return next;
  });
  return [collapsed, toggle] as const;
}
