import type { ReactNode } from "react";

function formatInlineMarkdown(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /!\[([^\]]*)\]\((https?:\/\/[^\s)]+)\)|\$([^$\n]+)\$|(\*\*|__|\*|_)(.+?)\4|`([^`]+)`/g;
  let previousIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > previousIndex) {
      nodes.push(text.slice(previousIndex, match.index));
    }

    if (match[1] !== undefined) {
      let imageIsAllowed = false;
      try {
        const imageUrl = new URL(match[2]);
        imageIsAllowed = imageUrl.protocol === "https:"
          && imageUrl.hostname === "raw.githubusercontent.com"
          && imageUrl.pathname.startsWith("/PokeAPI/sprites/");
      } catch {
        imageIsAllowed = false;
      }
      nodes.push(
        imageIsAllowed
          ? <img key={match.index} className="assistant-image" src={match[2]} alt={match[1] || "Pokémon sprite"} loading="lazy" referrerPolicy="no-referrer" />
          : <span key={match.index} className="assistant-image-unavailable">{match[1] || "Image unavailable"}</span>,
      );
    } else if (match[3] !== undefined) {
      const expression = match[3]
        .replace(/\\times\b/g, " × ")
        .replace(/\\cdot\b/g, " · ")
        .replace(/\\div\b/g, " ÷ ")
        .replace(/\\leq?\b/g, " ≤ ")
        .replace(/\\geq?\b/g, " ≥ ")
        .replace(/\\neq\b/g, " ≠ ")
        .replace(/\\approx\b/g, " ≈ ")
        .replace(/\\pm\b/g, " ± ")
        .replace(/[ \t]*-[ \t]*/g, " − ")
        .replace(/[ \t]{2,}/g, " ")
        .trim();
      nodes.push(<span key={match.index} className="assistant-math">{expression}</span>);
    } else if (match[6] !== undefined) {
      nodes.push(<code key={match.index}>{match[6]}</code>);
    } else {
      const content = formatInlineMarkdown(match[5] ?? "");
      nodes.push(
        match[4].length === 2
          ? <strong key={match.index}>{content}</strong>
          : <em key={match.index}>{content}</em>,
      );
    }
    previousIndex = pattern.lastIndex;
  }

  if (previousIndex < text.length) nodes.push(text.slice(previousIndex));
  return nodes;
}

function getTableCells(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function isTableSeparator(line: string): boolean {
  const cells = getTableCells(line);
  return line.includes("|") && cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
}

export function formatAssistantResponse(text: string): ReactNode {
  const blocks: ReactNode[] = [];
  let paragraphLines: string[] = [];
  let listItems: string[] = [];
  let listKind: "ordered" | "unordered" | null = null;
  let codeLines: string[] | null = null;

  const flushParagraph = () => {
    if (!paragraphLines.length) return;
    blocks.push(
      <p key={`paragraph-${blocks.length}`}>
        {paragraphLines.map((line, index) => (
          <span key={index}>
            {index > 0 && <br />}
            {formatInlineMarkdown(line)}
          </span>
        ))}
      </p>,
    );
    paragraphLines = [];
  };

  const flushList = () => {
    if (!listKind) return;
    const key = `list-${blocks.length}`;
    const items = listItems.map((item, index) => (
      <li key={index}>{formatInlineMarkdown(item)}</li>
    ));
    blocks.push(listKind === "ordered" ? <ol key={key}>{items}</ol> : <ul key={key}>{items}</ul>);
    listItems = [];
    listKind = null;
  };

  const flushCode = () => {
    if (codeLines === null) return;
    blocks.push(
      <pre key={`code-${blocks.length}`}>
        <code>{codeLines.join("\n")}</code>
      </pre>,
    );
    codeLines = null;
  };

  const lines = text.trim().split(/\r?\n/);
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (/^\s*```/.test(line)) {
      flushParagraph();
      flushList();
      if (codeLines === null) codeLines = [];
      else flushCode();
      continue;
    }
    if (codeLines !== null) {
      codeLines.push(line);
      continue;
    }

    const separator = lines[index + 1];
    if (line.includes("|") && separator && isTableSeparator(separator)) {
      flushParagraph();
      flushList();
      const headers = getTableCells(line);
      const alignments = getTableCells(separator).map((cell) => {
        const startsWithColon = cell.startsWith(":");
        const endsWithColon = cell.endsWith(":");
        if (startsWithColon && endsWithColon) return "center" as const;
        if (endsWithColon) return "right" as const;
        return "left" as const;
      });
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
        rows.push(getTableCells(lines[index]));
        index += 1;
      }
      index -= 1;
      blocks.push(
        <div className="assistant-table-wrap" key={`table-${blocks.length}`}>
          <table>
            <thead>
              <tr>
                {headers.map((header, cellIndex) => (
                  <th key={cellIndex} style={{ textAlign: alignments[cellIndex] ?? "left" }}>
                    {formatInlineMarkdown(header)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {headers.map((_, cellIndex) => (
                    <td key={cellIndex} style={{ textAlign: alignments[cellIndex] ?? "left" }}>
                      {formatInlineMarkdown(row[cellIndex] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      flushParagraph();
      flushList();
      const key = `heading-${blocks.length}`;
      const content = formatInlineMarkdown(heading[2]);
      const Heading = heading[1].length <= 2 ? "h3" : "h4";
      blocks.push(<Heading key={key}>{content}</Heading>);
      continue;
    }

    if (/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
      flushParagraph();
      flushList();
      blocks.push(<hr key={`rule-${blocks.length}`} />);
      continue;
    }

    const unorderedItem = line.match(/^\s*[-+*]\s+(.+)$/);
    const orderedItem = line.match(/^\s*\d+[.)]\s+(.+)$/);
    const item = unorderedItem?.[1] ?? orderedItem?.[1];
    if (item !== undefined) {
      flushParagraph();
      const nextKind = orderedItem ? "ordered" : "unordered";
      if (listKind && listKind !== nextKind) flushList();
      listKind = nextKind;
      listItems.push(item);
      continue;
    }

    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }

    flushList();
    paragraphLines.push(line.trim());
  }

  flushParagraph();
  flushList();
  flushCode();
  return <div className="assistant-formatted">{blocks}</div>;
}
