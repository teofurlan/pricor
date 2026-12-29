import { useEffect, useId, useMemo, useState, type KeyboardEvent } from "react";
import { useI18n } from "../../i18n";

interface Props {
  id?: string;
  value: string;
  ariaLabel?: string;
  suppliers: string[];
  disabled?: boolean;
  /** Optional badge shown next to each option (for example "Saved plan" on the upload form). */
  optionTag?: string;
  /** Optional confirmation shown below the field when the typed value matches a saved supplier exactly. */
  exactMatchHint?: string;
  onChange(value: string): void;
}

/** Accent- and case-insensitive normalization for filtering saved supplier names. */
function foldForFilter(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase();
}

/** Mirrors backend `lookup_key` (preserves accents) so the reuse mark matches server plan lookup. */
function normalizeLookupKey(text: string): string {
  return text
    .replace(/[\u200b-\u200d\ufeff]/g, "")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase();
}

/** Free-text supplier input with an in-world dropdown of saved suppliers. */
export function SupplierCombobox({
  id,
  value,
  ariaLabel,
  suppliers,
  disabled = false,
  optionTag,
  exactMatchHint,
  onChange,
}: Props) {
  const { t } = useI18n();
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  const matches = useMemo(() => {
    if (suppliers.length === 0) return [];
    const query = foldForFilter(value);
    if (!query) return suppliers;
    const prefix: string[] = [];
    const contains: string[] = [];
    for (const supplier of suppliers) {
      const folded = foldForFilter(supplier);
      if (folded.startsWith(query)) prefix.push(supplier);
      else if (folded.includes(query)) contains.push(supplier);
    }
    return [...prefix, ...contains];
  }, [suppliers, value]);

  const exactSavedMatch = useMemo(() => {
    if (!exactMatchHint) return false;
    const key = normalizeLookupKey(value);
    return key !== "" && suppliers.some((supplier) => normalizeLookupKey(supplier) === key);
  }, [exactMatchHint, suppliers, value]);

  const showList = !disabled && open && matches.length > 0;
  const boundedActive = activeIndex >= 0 && activeIndex < matches.length ? activeIndex : -1;
  const activeOptionId = showList && boundedActive >= 0 ? `${listId}-opt-${boundedActive}` : undefined;

  useEffect(() => {
    if (!disabled) return;
    setOpen(false);
    setActiveIndex(-1);
  }, [disabled]);

  useEffect(() => {
    if (!activeOptionId) return;
    document.getElementById(activeOptionId)?.scrollIntoView?.({ block: "nearest" });
  }, [activeOptionId]);

  function selectOption(name: string) {
    onChange(name);
    setOpen(false);
    setActiveIndex(-1);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (disabled) return;
    if (event.key === "Enter") {
      if (showList && boundedActive >= 0) {
        event.preventDefault();
        selectOption(matches[boundedActive]);
        return;
      }
      if (open) {
        setOpen(false);
        setActiveIndex(-1);
      }
      return;
    }
    if (matches.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        setActiveIndex(0);
      } else {
        setActiveIndex((current) => (current + 1) % matches.length);
      }
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        setActiveIndex(matches.length - 1);
      } else {
        setActiveIndex((current) => (current <= 0 ? matches.length - 1 : current - 1));
      }
      return;
    }
    if (event.key === "Escape" && open) {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      setActiveIndex(-1);
    }
  }

  return (
    <div className="supplier-combo">
      <div className="supplier-combo__control">
        <input
          id={id}
          aria-label={ariaLabel}
          value={value}
          disabled={disabled}
          autoComplete="off"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={showList}
          aria-controls={showList ? listId : undefined}
          aria-activedescendant={activeOptionId}
          onFocus={() => {
            if (matches.length > 0) setOpen(true);
          }}
          onClick={() => {
            if (matches.length > 0) setOpen(true);
          }}
          onBlur={() => {
            setOpen(false);
            setActiveIndex(-1);
          }}
          onChange={(event) => {
            onChange(event.target.value);
            setOpen(true);
            setActiveIndex(-1);
          }}
          onKeyDown={handleKeyDown}
        />
        {showList && (
          <ul
            id={listId}
            role="listbox"
            aria-label={t("upload.savedSuppliers")}
            className="supplier-combo__list"
          >
            {matches.map((supplier, index) => {
              const active = index === boundedActive;
              return (
                <li
                  key={supplier}
                  id={`${listId}-opt-${index}`}
                  role="option"
                  aria-selected={active}
                  className={`supplier-combo__option${active ? " supplier-combo__option--active" : ""}`}
                  onMouseDown={(event) => event.preventDefault()}
                  onMouseEnter={() => setActiveIndex(index)}
                  onClick={() => selectOption(supplier)}
                >
                  <span className="supplier-combo__name">{supplier}</span>
                  {optionTag && <span className="supplier-combo__tag">{optionTag}</span>}
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {exactMatchHint && exactSavedMatch && (
        <span className="supplier-combo__match">{exactMatchHint}</span>
      )}
    </div>
  );
}
