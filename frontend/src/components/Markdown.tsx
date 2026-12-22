import type * as React from "react";

/**
 * Small Markdown renderer for assistant answers: headings (#–###), bullet and numbered lists,
 * tables, paragraphs, **bold**, *italic* and `code`. No HTML from the model is ever injected.
 */
function inline(text: string, key: string): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*|_[^_\s][^_]*_)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    const k = `${key}-${i++}`;
    if (t.startsWith("**")) out.push(<b key={k} className="font-semibold text-ink">{t.slice(2, -2)}</b>);
    else if (t.startsWith("`")) out.push(<code key={k} className="rounded-[3px] bg-surface-sunken px-1 font-mono text-code">{t.slice(1, -1)}</code>);
    else out.push(<em key={k} className="text-ink-muted">{t.slice(1, -1)}</em>);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const isTableRow = (l: string) => /^\s*\|.*\|\s*$/.test(l);
const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r/g, "").split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const k = `b${i}`;
    if (!line.trim()) { i++; continue; }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      blocks.push(<h4 key={k} className="mt-space-2 text-heading text-ink first:mt-0">{inline(h[2], k)}</h4>);
      i++;
      continue;
    }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]/.test(line);
      const items: string[] = [];
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ""));
      const List = ordered ? "ol" : "ul";
      blocks.push(
        <List key={k} className={`grid gap-space-1 pl-space-5 ${ordered ? "list-decimal" : "list-disc"} marker:text-ink-subtle`}>
          {items.map((t, j) => <li key={j}>{inline(t, `${k}-${j}`)}</li>)}
        </List>,
      );
      continue;
    }
    if (isTableRow(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = cells(line);
      i += 2;
      const body: string[][] = [];
      while (i < lines.length && isTableRow(lines[i])) body.push(cells(lines[i++]));
      blocks.push(
        <div key={k} className="overflow-x-auto">
          <table className="w-full text-body-sm">
            <thead><tr>{head.map((c, j) => <th key={j} className="border-b border-line py-space-1 pr-space-3 text-left font-medium text-ink-muted">{inline(c, `${k}h${j}`)}</th>)}</tr></thead>
            <tbody className="tabular">{body.map((r, ri) => <tr key={ri}>{r.map((c, j) => <td key={j} className="border-b border-line py-space-1 pr-space-3">{inline(c, `${k}r${ri}c${j}`)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      );
      continue;
    }
    const para: string[] = [lines[i++]]; // always consume at least one line
    while (i < lines.length && lines[i].trim() && !/^(#{1,4})\s|^\s*([-*•]|\d+[.)])\s+/.test(lines[i]) && !isTableRow(lines[i])) para.push(lines[i++]);
    blocks.push(<p key={k}>{inline(para.join(" "), k)}</p>);
  }
  return <div className="grid gap-space-2 text-body text-ink">{blocks}</div>;
}
