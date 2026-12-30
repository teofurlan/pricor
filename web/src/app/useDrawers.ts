import { useCallback, useState } from "react";
import type { Memory } from "../shared/api/types";

/** Which side drawer is open (only one at a time), plus the notes the memory drawer reports. */
export function useDrawers() {
  const [memories, setMemories] = useState<Memory[]>([]);
  const [memoryOpen, setMemoryOpen] = useState(false);
  // The assistant inside the questions step; the global one is a drawer of the shell.
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [globalAssistantOpen, setGlobalAssistantOpen] = useState(false);
  const [highlightedMemoryId, setHighlightedMemoryId] = useState<string | null>(null);
  const [memoryInitialSupplier, setMemoryInitialSupplier] = useState<string | null>(null);
  const openNotesDrawer = () => {
    setAssistantOpen(false);
    setGlobalAssistantOpen(false);
    setHighlightedMemoryId(null);
    setMemoryInitialSupplier(null);
    setMemoryOpen(true);
  };
  const openNotesForSupplier = (supplierName: string) => {
    setAssistantOpen(false);
    setGlobalAssistantOpen(false);
    setHighlightedMemoryId(null);
    setMemoryInitialSupplier(supplierName);
    setMemoryOpen(true);
  };
  const toggleGlobalAssistantDrawer = () => {
    setGlobalAssistantOpen((currentlyOpen) => {
      if (!currentlyOpen) {
        setMemoryOpen(false);
        setAssistantOpen(false);
      }
      return !currentlyOpen;
    });
  };
  const handleAssistantOpenChange = useCallback((next: boolean) => {
    if (next) {
      setMemoryOpen(false);
      setGlobalAssistantOpen(false);
    }
    setAssistantOpen(next);
  }, []);
  return {
    memories, setMemories, memoryOpen, setMemoryOpen,
    assistantOpen, setAssistantOpen, globalAssistantOpen, setGlobalAssistantOpen,
    highlightedMemoryId, setHighlightedMemoryId,
    memoryInitialSupplier, setMemoryInitialSupplier,
    openNotesDrawer, openNotesForSupplier, toggleGlobalAssistantDrawer, handleAssistantOpenChange,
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
