import { Fragment, type ReactNode } from "react";

const INLINE_RE = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\*(?!\s)[^*\n]+(?<!\s)\*)/g;

function renderInline(text: string): ReactNode[] {
  const parts = text.split(INLINE_RE);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return <code key={idx} className="ask__code">{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <em key={idx}>{part.slice(1, -1)}</em>;
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

type Block =
  | { kind: "heading"; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "ol"; items: string[] }
  | { kind: "p"; lines: string[] };

const BULLET_RE = /^\s*[-*•]\s+(.*)$/;
const ORDERED_RE = /^\s*\d+[.)]\s+(.*)$/;
const HEADING_RE = /^\s*#{1,4}\s+(.*)$/;

function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];

  for (const raw of lines) {
    const trimmed = raw.trim();
    if (trimmed === "") {
      blocks.push({ kind: "p", lines: [] });
      continue;
    }
    const heading = raw.match(HEADING_RE);
    if (heading) {
      blocks.push({ kind: "heading", text: heading[1].trim() });
      continue;
    }
    const bullet = raw.match(BULLET_RE);
    if (bullet) {
      const prev = blocks[blocks.length - 1];
      if (prev && prev.kind === "ul") prev.items.push(bullet[1]);
      else blocks.push({ kind: "ul", items: [bullet[1]] });
      continue;
    }
    const ordered = raw.match(ORDERED_RE);
    if (ordered) {
      const prev = blocks[blocks.length - 1];
      if (prev && prev.kind === "ol") prev.items.push(ordered[1]);
      else blocks.push({ kind: "ol", items: [ordered[1]] });
      continue;
    }
    const prev = blocks[blocks.length - 1];
    if (prev && prev.kind === "p" && prev.lines.length > 0) {
      prev.lines.push(raw);
    } else if (prev && prev.kind === "p" && prev.lines.length === 0) {
      prev.lines.push(raw);
    } else {
      blocks.push({ kind: "p", lines: [raw] });
    }
  }

  return blocks.filter((b) => !(b.kind === "p" && b.lines.length === 0));
}

/** Minimal, XSS-safe Markdown renderer for assistant replies (no HTML injection). */
export function ChatMessageText({ text }: { text: string }) {
  const blocks = parseBlocks(text);
  return (
    <div className="ask__body">
      {blocks.map((block, index) => {
        if (block.kind === "heading") {
          return <p key={index} className="ask__heading"><strong>{renderInline(block.text)}</strong></p>;
        }
        if (block.kind === "ul") {
          return (
            <ul key={index} className="ask__list">
              {block.items.map((item, i) => <li key={i}>{renderInline(item)}</li>)}
            </ul>
          );
        }
        if (block.kind === "ol") {
          return (
            <ol key={index} className="ask__list ask__list--ordered">
              {block.items.map((item, i) => <li key={i}>{renderInline(item)}</li>)}
            </ol>
          );
        }
        return (
          <p key={index} className="ask__text">
            {block.lines.map((line, i) => (
              <Fragment key={i}>
                {i > 0 && <br />}
                {renderInline(line)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}
