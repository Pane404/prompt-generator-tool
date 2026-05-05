function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function sanitizeUrl(url) {
  const trimmed = String(url ?? "").trim();
  if (!trimmed) {
    return "";
  }

  if (/^(https?:|mailto:)/i.test(trimmed)) {
    return escapeHtml(trimmed);
  }

  return "";
}

function applyInlineMarkdown(value) {
  const tokens = [];
  let html = escapeHtml(value);

  html = html.replace(/`([^`]+)`/g, (_, code) => {
    const token = `__CODE_${tokens.length}__`;
    tokens.push(`<code>${code}</code>`);
    return token;
  });

  html = html.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_, label, href) => {
    const safeHref = sanitizeUrl(href);
    if (!safeHref) {
      return label;
    }
    const token = `__LINK_${tokens.length}__`;
    tokens.push(`<a href="${safeHref}" target="_blank" rel="noreferrer noopener">${label}</a>`);
    return token;
  });

  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  html = html.replace(/~~([^~]+)~~/g, "<del>$1</del>");

  tokens.forEach((snippet, index) => {
    html = html.replace(`__CODE_${index}__`, snippet);
    html = html.replace(`__LINK_${index}__`, snippet);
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

    const body = listItems.map((item) => `<li>${applyInlineMarkdown(item)}</li>`).join("");
    html.push(`<${listType}>${body}</${listType}>`);
    listType = null;
    listItems = [];
  };

  const flushCode = () => {
    html.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
    codeLines = [];
  };

  for (const rawLine of lines) {
    const line = rawLine ?? "";

    if (line.trim().startsWith("```")) {
      flushParagraph();
      flushList();
      if (inCodeBlock) {
        flushCode();
        inCodeBlock = false;
      } else {
        inCodeBlock = true;
        codeLines = [];
      }
      continue;
    }

    if (inCodeBlock) {
      codeLines.push(line);
      continue;
    }

    if (!line.trim()) {
      flushParagraph();
      flushList();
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

    const quoteMatch = line.match(/^>\s?(.*)$/);
    if (quoteMatch) {
      flushParagraph();
      flushList();
      html.push(`<blockquote><p>${applyInlineMarkdown(quoteMatch[1])}</p></blockquote>`);
      continue;
    }

    const orderedMatch = line.match(/^\d+\.\s+(.*)$/);
    if (orderedMatch) {
      flushParagraph();
      if (listType && listType !== "ol") {
        flushList();
      }
      listType = "ol";
      listItems.push(orderedMatch[1]);
      continue;
    }

    const unorderedMatch = line.match(/^[-*]\s+(.*)$/);
    if (unorderedMatch) {
      flushParagraph();
      if (listType && listType !== "ul") {
        flushList();
      }
      listType = "ul";
      listItems.push(unorderedMatch[1]);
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

  return html.join("");
}

export function renderMarkdownInto(element, markdown) {
  element.innerHTML = renderMarkdown(markdown);
}

