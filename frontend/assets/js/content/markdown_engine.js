const ALLOWED_TAGS = new Set([
  "a",
  "blockquote",
  "br",
  "code",
  "del",
  "em",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
  "hr",
  "li",
  "ol",
  "p",
  "pre",
  "strong",
  "table",
  "tbody",
  "td",
  "th",
  "thead",
  "tr",
  "ul",
]);

const ALLOWED_ATTRIBUTES = {
  a: new Set(["href", "target", "rel"]),
  code: new Set(["class"]),
  li: new Set(["class"]),
  pre: new Set(["data-language"]),
  td: new Set(["align"]),
  th: new Set(["align"]),
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function sanitizeUrl(url) {
  const trimmed = String(url ?? "").trim();
  if (!trimmed) {
    return "";
  }

  if (/^(https?:|mailto:)/i.test(trimmed)) {
    return trimmed;
  }

  return "";
}

function sanitizeLanguage(value) {
  const normalized = String(value ?? "").trim().toLowerCase();
  return /^[a-z0-9#+._-]{1,32}$/.test(normalized) ? normalized : "";
}

function sanitizeClassName(tagName, value) {
  const tokens = String(value ?? "")
    .split(/\s+/)
    .map((item) => item.trim())
    .filter(Boolean);

  const safeTokens = tokens.filter((token) => {
    if (tagName === "li") {
      return token === "task-item" || token === "is-checked";
    }
    if (tagName === "code") {
      return /^language-[a-z0-9#+._-]{1,32}$/i.test(token);
    }
    return false;
  });

  return safeTokens.join(" ");
}

function unwrapElement(element) {
  const parent = element.parentNode;
  if (!parent) {
    return;
  }
  while (element.firstChild) {
    parent.insertBefore(element.firstChild, element);
  }
  parent.removeChild(element);
}

function sanitizeHtml(html) {
  if (typeof DOMParser === "undefined") {
    return html;
  }

  const parser = new DOMParser();
  const documentNode = parser.parseFromString(`<body>${html}</body>`, "text/html");
  const body = documentNode.body;
  const elements = Array.from(body.querySelectorAll("*"));

  elements.forEach((element) => {
    const tagName = element.tagName.toLowerCase();
    if (!ALLOWED_TAGS.has(tagName)) {
      unwrapElement(element);
      return;
    }

    Array.from(element.attributes).forEach((attribute) => {
      const attributeName = attribute.name.toLowerCase();
      const allowed = ALLOWED_ATTRIBUTES[tagName];

      if (!allowed || !allowed.has(attributeName) || attributeName.startsWith("on")) {
        element.removeAttribute(attribute.name);
        return;
      }

      if (attributeName === "href") {
        const safeHref = sanitizeUrl(attribute.value);
        if (!safeHref) {
          unwrapElement(element);
          return;
        }
        element.setAttribute("href", safeHref);
        element.setAttribute("target", "_blank");
        element.setAttribute("rel", "noreferrer noopener");
      }

      if (attributeName === "class") {
        const safeClassName = sanitizeClassName(tagName, attribute.value);
        if (!safeClassName) {
          element.removeAttribute("class");
          return;
        }
        element.setAttribute("class", safeClassName);
      }

      if (attributeName === "data-language") {
        const safeLanguage = sanitizeLanguage(attribute.value);
        if (!safeLanguage) {
          element.removeAttribute("data-language");
          return;
        }
        element.setAttribute("data-language", safeLanguage);
      }
    });
  });

  return body.innerHTML;
}

function applyInlineMarkdown(value) {
  const tokens = [];
  let html = escapeHtml(value);

  html = html.replace(/`([^`]+)`/g, (_, code) => {
    const token = `__INLINE_${tokens.length}__`;
    tokens.push(`<code>${escapeHtml(code)}</code>`);
    return token;
  });

  html = html.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_, label, href) => {
    const safeHref = sanitizeUrl(href);
    if (!safeHref) {
      return escapeHtml(label);
    }
    const token = `__INLINE_${tokens.length}__`;
    tokens.push(
      `<a href="${escapeHtml(safeHref)}" target="_blank" rel="noreferrer noopener">${escapeHtml(label)}</a>`
    );
    return token;
  });

  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  html = html.replace(/~~([^~]+)~~/g, "<del>$1</del>");

  tokens.forEach((snippet, index) => {
    html = html.replace(`__INLINE_${index}__`, snippet);
  });

  return html;
}

function paragraphFromLines(lines) {
  if (!lines.length) {
    return "";
  }
  const content = lines.map((line) => applyInlineMarkdown(line)).join("<br>");
  return `<p>${content}</p>`;
}

function splitTableCells(line) {
  const normalized = String(line ?? "").trim().replace(/^\|/, "").replace(/\|$/, "");
  return normalized.split("|").map((cell) => cell.trim());
}

function isTableDelimiter(line) {
  const cells = splitTableCells(line);
  return cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
}

function resolveTableAlignment(marker) {
  if (marker.startsWith(":") && marker.endsWith(":")) {
    return "center";
  }
  if (marker.endsWith(":")) {
    return "right";
  }
  if (marker.startsWith(":")) {
    return "left";
  }
  return "";
}

function renderTable(headerLine, delimiterLine, bodyLines) {
  const headers = splitTableCells(headerLine);
  const alignments = splitTableCells(delimiterLine).map(resolveTableAlignment);
  const headerHtml = headers
    .map((cell, index) => {
      const align = alignments[index] ? ` align="${alignments[index]}"` : "";
      return `<th${align}>${applyInlineMarkdown(cell)}</th>`;
    })
    .join("");
  const bodyHtml = bodyLines
    .map((rowLine) => {
      const cells = splitTableCells(rowLine);
      const rowCells = headers.map((_, index) => {
        const align = alignments[index] ? ` align="${alignments[index]}"` : "";
        return `<td${align}>${applyInlineMarkdown(cells[index] ?? "")}</td>`;
      });
      return `<tr>${rowCells.join("")}</tr>`;
    })
    .join("");

  return `<table><thead><tr>${headerHtml}</tr></thead><tbody>${bodyHtml}</tbody></table>`;
}

export function renderMarkdown(markdown) {
  const source = String(markdown ?? "").replace(/\r\n?/g, "\n").trim();
  if (!source) {
    return '<p class="empty-copy">暂无内容。</p>';
  }

  const lines = source.split("\n");
  const html = [];
  let paragraph = [];
  let listType = null;
  let listItems = [];
  let inCodeBlock = false;
  let codeLanguage = "";
  let codeLines = [];

  const flushParagraph = () => {
    const block = paragraphFromLines(paragraph);
    if (block) {
      html.push(block);
    }
    paragraph = [];
  };

  const flushList = () => {
    if (!listType || !listItems.length) {
      listType = null;
      listItems = [];
      return;
    }

    const body = listItems
      .map((item) => {
        const classes = [];
        if (item.isTask) {
          classes.push("task-item");
        }
        if (item.isChecked) {
          classes.push("is-checked");
        }
        const className = classes.length ? ` class="${classes.join(" ")}"` : "";
        return `<li${className}>${applyInlineMarkdown(item.content)}</li>`;
      })
      .join("");
    html.push(`<${listType}>${body}</${listType}>`);
    listType = null;
    listItems = [];
  };

  const flushCode = () => {
    const safeLanguage = sanitizeLanguage(codeLanguage);
    const languageAttribute = safeLanguage ? ` data-language="${escapeHtml(safeLanguage)}"` : "";
    const codeClass = safeLanguage ? ` class="language-${escapeHtml(safeLanguage)}"` : "";
    html.push(
      `<pre${languageAttribute}><code${codeClass}>${escapeHtml(codeLines.join("\n"))}</code></pre>`
    );
    codeLines = [];
    codeLanguage = "";
  };

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index] ?? "";
    const trimmed = line.trim();

    const codeFenceMatch = trimmed.match(/^```([^`]*)$/);
    if (codeFenceMatch) {
      flushParagraph();
      flushList();
      if (inCodeBlock) {
        flushCode();
        inCodeBlock = false;
      } else {
        inCodeBlock = true;
        codeLanguage = codeFenceMatch[1].trim();
        codeLines = [];
      }
      continue;
    }

    if (inCodeBlock) {
      codeLines.push(line);
      continue;
    }

    if (!trimmed) {
      flushParagraph();
      flushList();
      continue;
    }

    if (line.includes("|") && index + 1 < lines.length && isTableDelimiter(lines[index + 1] ?? "")) {
      flushParagraph();
      flushList();
      const bodyLines = [];
      let cursor = index + 2;
      while (cursor < lines.length) {
        const nextLine = lines[cursor] ?? "";
        if (!nextLine.trim() || !nextLine.includes("|")) {
          break;
        }
        bodyLines.push(nextLine);
        cursor += 1;
      }
      html.push(renderTable(line, lines[index + 1], bodyLines));
      index = cursor - 1;
      continue;
    }

    const headingMatch = line.match(/^(#{1,6})\s+(.*)$/);
    if (headingMatch) {
      flushParagraph();
      flushList();
      const level = headingMatch[1].length;
      html.push(`<h${level}>${applyInlineMarkdown(headingMatch[2])}</h${level}>`);
      continue;
    }

    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      flushParagraph();
      flushList();
      html.push("<hr>");
      continue;
    }

    const quoteMatch = line.match(/^>\s?(.*)$/);
    if (quoteMatch) {
      flushParagraph();
      flushList();
      const quoteLines = [quoteMatch[1]];
      while (index + 1 < lines.length) {
        const nextQuoteMatch = (lines[index + 1] ?? "").match(/^>\s?(.*)$/);
        if (!nextQuoteMatch) {
          break;
        }
        quoteLines.push(nextQuoteMatch[1]);
        index += 1;
      }
      html.push(`<blockquote>${paragraphFromLines(quoteLines)}</blockquote>`);
      continue;
    }

    const orderedMatch = line.match(/^\d+\.\s+(.*)$/);
    if (orderedMatch) {
      flushParagraph();
      if (listType && listType !== "ol") {
        flushList();
      }
      listType = "ol";
      const taskMatch = orderedMatch[1].match(/^\[( |x|X)\]\s+(.*)$/);
      listItems.push({
        content: taskMatch ? taskMatch[2] : orderedMatch[1],
        isTask: Boolean(taskMatch),
        isChecked: Boolean(taskMatch && /[xX]/.test(taskMatch[1])),
      });
      continue;
    }

    const unorderedMatch = line.match(/^[-*+]\s+(.*)$/);
    if (unorderedMatch) {
      flushParagraph();
      if (listType && listType !== "ul") {
        flushList();
      }
      listType = "ul";
      const taskMatch = unorderedMatch[1].match(/^\[( |x|X)\]\s+(.*)$/);
      listItems.push({
        content: taskMatch ? taskMatch[2] : unorderedMatch[1],
        isTask: Boolean(taskMatch),
        isChecked: Boolean(taskMatch && /[xX]/.test(taskMatch[1])),
      });
      continue;
    }

    if (listType) {
      flushList();
    }
    paragraph.push(line);
  }

  flushParagraph();
  flushList();

  if (inCodeBlock) {
    flushCode();
  }

  return sanitizeHtml(html.join(""));
}

export function renderMarkdownInto(element, markdown) {
  element.innerHTML = renderMarkdown(markdown);
}
