import { renderMarkdownInto } from "../content/markdown.js";

import { renderMarkdownInto as renderMarkdownIntoSafe } from "../content/markdown_engine.js";

function toggleModal(element, visible) {
  element.classList.toggle("hidden", !visible);
  element.setAttribute("aria-hidden", String(!visible));
}

function renderRoundSections(container, sections) {
  container.innerHTML = "";

  const grid = document.createElement("div");
  grid.className = "round-preview-columns";

  sections.forEach((section) => {
    const panel = document.createElement("section");
    panel.className = "round-preview-panel";

    const heading = document.createElement("div");
    heading.className = "round-preview-heading";
    heading.textContent = section.title;

    const body = document.createElement("div");
    body.className = "round-preview-body markdown-surface";
    renderMarkdownIntoSafe(body, section.markdown);

    panel.appendChild(heading);
    panel.appendChild(body);
    grid.appendChild(panel);
  });

  container.appendChild(grid);
}

export function createEditorModal(elements) {
  const {
    modal,
    title,
    input,
    preview,
    toggleButton,
    closeButton,
  } = elements;

  let currentOnSave = null;
  let isEditMode = false;

  const render = () => {
    renderMarkdownIntoSafe(preview, input.value);
    input.classList.toggle("hidden", !isEditMode);
    preview.classList.toggle("hidden", isEditMode);
    toggleButton.textContent = isEditMode ? "VIEW" : "EDIT";
  };

  const open = ({ modalTitle, value, onSave }) => {
    title.textContent = modalTitle;
    input.value = value ?? "";
    currentOnSave = onSave;
    isEditMode = false;
    render();
    toggleModal(modal, true);
  };

  const close = () => {
    if (typeof currentOnSave === "function") {
      currentOnSave(input.value);
    }
    toggleModal(modal, false);
  };

  toggleButton.addEventListener("click", () => {
    isEditMode = !isEditMode;
    render();
  });

  closeButton.addEventListener("click", close);
  modal.addEventListener("click", (event) => {
    if (event.target === modal) {
      close();
    }
  });

  return { open, close };
}

export function createPreviewModal(elements) {
  const {
    modal,
    title,
    content,
    closeButton,
  } = elements;

  const open = ({ modalTitle, markdown, sections }) => {
    title.textContent = modalTitle;
    if (Array.isArray(sections) && sections.length) {
      content.classList.add("round-preview-layout");
      renderRoundSections(content, sections);
    } else {
      content.classList.remove("round-preview-layout");
      renderMarkdownIntoSafe(content, markdown);
    }
    toggleModal(modal, true);
  };

  const close = () => {
    toggleModal(modal, false);
  };

  closeButton.addEventListener("click", close);
  modal.addEventListener("click", (event) => {
    if (event.target === modal) {
      close();
    }
  });

  return { open, close };
}
