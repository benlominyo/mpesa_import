/**
 * A modal confirmation built on <dialog>. Resolves true only when the owner
 * presses the confirm button; Escape and Cancel resolve false.
 */
export function confirmAction(options: { title: string; lines: string[]; confirmLabel: string }): Promise<boolean> {
  const dialog = document.createElement("dialog");
  dialog.className = "confirm-dialog";
  const heading = document.createElement("h2");
  heading.id = `confirm-${Date.now()}`;
  heading.textContent = options.title;
  dialog.setAttribute("aria-labelledby", heading.id);
  const list = document.createElement("ul");
  for (const line of options.lines) {
    const li = document.createElement("li");
    li.textContent = line;
    list.append(li);
  }
  const actions = document.createElement("div");
  actions.className = "dialog-actions";
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "button secondary";
  cancel.textContent = "Cancel";
  const confirm = document.createElement("button");
  confirm.type = "button";
  confirm.className = "button";
  confirm.textContent = options.confirmLabel;
  actions.append(cancel, confirm);
  dialog.append(heading, list, actions);
  document.body.append(dialog);

  return new Promise((resolve) => {
    const finish = (value: boolean) => {
      dialog.close();
      dialog.remove();
      resolve(value);
    };
    cancel.addEventListener("click", () => finish(false));
    confirm.addEventListener("click", () => finish(true));
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      finish(false);
    });
    dialog.showModal();
    cancel.focus();
  });
}
