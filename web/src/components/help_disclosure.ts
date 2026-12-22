let nextId = 0;

/**
 * A "?" button that shows and hides one help paragraph. The paragraph is also
 * linked to `describes` (a form control) with aria-describedby when given.
 */
export function helpDisclosure(label: string, text: string, describes?: HTMLElement) {
  const id = `help-${++nextId}`;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "help-toggle";
  button.setAttribute("aria-expanded", "false");
  button.setAttribute("aria-controls", id);
  button.setAttribute("aria-label", `Help: ${label}`);
  button.textContent = "?";

  const panel = document.createElement("p");
  panel.id = id;
  panel.className = "help-text";
  panel.hidden = true;
  panel.textContent = text;

  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(open));
    panel.hidden = !open;
  });
  if (describes) describes.setAttribute("aria-describedby", id);
  return { button, panel };
}
