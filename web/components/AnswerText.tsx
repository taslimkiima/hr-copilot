import { Fragment, type ReactNode } from "react";

// Claude answers in light Markdown: paragraphs, "- " or "1. " lists, **bold**, and our [n] citation markers.
// A small renderer covers that without pulling in a Markdown library.

function inline(text: string, onCite: (n: number) => void): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\[\d+\])/g).map((part, i) => {
    const bold = part.match(/^\*\*([^*]+)\*\*$/);
    if (bold) return <strong key={i}>{bold[1]}</strong>;
    const cite = part.match(/^\[(\d+)\]$/);
    if (cite) {
      const n = Number(cite[1]);
      return (
        <button
          key={i}
          type="button"
          onClick={() => onCite(n)}
          className="mx-0.5 rounded bg-teal-100 px-1 align-super text-[0.7em] font-semibold text-teal-800 hover:bg-teal-200 dark:bg-teal-900/60 dark:text-teal-200"
          aria-label={`Kutipan ${n}`}
        >
          {n}
        </button>
      );
    }
    return <Fragment key={i}>{part}</Fragment>;
  });
}

export default function AnswerText({ text, onCite }: { text: string; onCite: (n: number) => void }) {
  const blocks = text.trim().split(/\n\s*\n/);
  return (
    <div className="space-y-3 leading-relaxed">
      {blocks.map((block, i) => {
        const lines = block.split("\n");
        const bullets = lines.every((l) => /^\s*([-*]|\d+\.)\s+/.test(l));
        if (bullets) {
          const ordered = /^\s*\d+\./.test(lines[0]);
          const items = lines.map((l, j) => <li key={j}>{inline(l.replace(/^\s*([-*]|\d+\.)\s+/, ""), onCite)}</li>);
          return ordered ? (
            <ol key={i} className="list-decimal space-y-1 pl-6">{items}</ol>
          ) : (
            <ul key={i} className="list-disc space-y-1 pl-6">{items}</ul>
          );
        }
        const heading = block.match(/^#{1,4}\s+(.*)$/);
        if (heading && lines.length === 1) {
          return <h3 key={i} className="pt-1 font-semibold">{inline(heading[1], onCite)}</h3>;
        }
        return (
          <p key={i}>
            {lines.map((l, j) => (
              <Fragment key={j}>
                {j > 0 && <br />}
                {inline(l, onCite)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}
