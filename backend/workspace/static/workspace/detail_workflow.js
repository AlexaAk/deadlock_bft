{
  const labels = JSON.parse(document.getElementById("workspace-workflow-comments").textContent);
  const select = document.getElementById("workflow-status");
  const comment = document.getElementById("workflow-comment");
  const field = comment.closest("[data-workflow-comment]");
  const label = field.querySelector("label");
  const drafts = new Map();
  let action = select.value;
  drafts.set(action, comment.value);

  function showCommentForAction() {
    const required = Object.hasOwn(labels, action);
    field.hidden = !required;
    comment.required = required;
    comment.disabled = !required;
    comment.value = drafts.get(action) ?? "";
    if (required) label.textContent = labels[action];
  }

  select.addEventListener("change", () => {
    if (!comment.disabled) drafts.set(action, comment.value);
    action = select.value;
    showCommentForAction();
  });
  showCommentForAction();
}
