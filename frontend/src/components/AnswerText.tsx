import { Fragment, ReactNode } from "react";

// Render a small Markdown subset as React elements. Source text is never HTML.
function inline(text: string): ReactNode[] {
  const tokens = text.match(/\\[\\*_\x60]|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*|\x60[^\x60\n]+\x60|[^\\*_`]+|./g) || [];
  return tokens.map((token, i) => {
    if (/^\\[\\*_`]$/.test(token)) return <Fragment key={i}>{token.slice(1)}</Fragment>;
    if ((token.startsWith("**") && token.endsWith("**")) || (token.startsWith("__") && token.endsWith("__"))) {
      return <strong key={i}>{token.slice(2, -2)}</strong>;
    }
    if (token.startsWith("*") && token.endsWith("*") && token.length > 2) return <em key={i}>{token.slice(1, -1)}</em>;
    if (token.startsWith("`") && token.endsWith("`") && token.length > 2) return <code key={i}>{token.slice(1, -1)}</code>;
    return <Fragment key={i}>{token}</Fragment>;
  });
}

export function AnswerText({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i].trim();
    if (!line) { i++; continue; }
    const heading = line.match(/^#{1,6}\s+(.+)$/);
    if (heading) {
      blocks.push(<h3 key={i} className="font-semibold text-lg">{inline(heading[1])}</h3>);
      i++; continue;
    }
    const list = line.match(/^(?:([-*])\s+|(\d+)[.)]\s+)(.+)$/);
    if (list) {
      const start = i;
      const ordered = Boolean(list[2]);
      const items: ReactNode[] = [];
      while (i < lines.length) {
        const match = lines[i].trim().match(/^(?:([-*])\s+|(\d+)[.)]\s+)(.+)$/);
        if (!match || Boolean(match[2]) !== ordered) break;
        items.push(<li key={i}>{inline(match[3])}</li>);
        i++;
      }
      blocks.push(ordered
        ? <ol key={start} start={Number(list[2])} className="list-decimal space-y-1 pl-6">{items}</ol>
        : <ul key={start} className="list-disc space-y-1 pl-6">{items}</ul>);
      continue;
    }
    const start = i;
    const paragraph = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !/^(?:#{1,6}\s|[-*]\s|\d+[.)]\s)/.test(lines[i].trim())) {
      paragraph.push(lines[i].trim()); i++;
    }
    blocks.push(<p key={start}>{inline(paragraph.join(" "))}</p>);
  }
  return <div className="space-y-3 text-[15px] leading-relaxed text-[var(--ink-primary)]">{blocks}</div>;
}
