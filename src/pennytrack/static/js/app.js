// Small enhancements only. Every page works without this file
// (docs/ui-design.md, section 6.9).
"use strict";

document.addEventListener("DOMContentLoaded", function () {
  // After a failed submit, move focus to the error summary so keyboard and
  // screen reader users land on the list of problems.
  var summary = document.querySelector("[data-error-summary]");
  if (summary) {
    summary.focus();
  }
});

// A form marked with data-busy-label shows that label on its button and
// disables it after one click, so a large import is not sent twice. Forms
// with the same label are alternatives, such as the two Import buttons, so
// they all wait for the one that was sent. Every value such a form sends is
// in a field, never on the button, so disabling the button loses nothing.
document.addEventListener("submit", function (event) {
  var form = event.target;
  var label = form.getAttribute("data-busy-label");
  if (label === null) {
    return;
  }
  if (form.hasAttribute("data-busy")) {
    event.preventDefault();
    return;
  }
  document.querySelectorAll("form[data-busy-label]").forEach(function (other) {
    if (other.getAttribute("data-busy-label") === label) {
      other.setAttribute("data-busy", "");
      other.querySelectorAll("button").forEach(function (button) {
        button.setAttribute("data-idle-label", button.textContent);
        button.disabled = true;
      });
    }
  });
  form.querySelectorAll("button").forEach(function (button) {
    button.textContent = label;
  });
});

// The Back button can bring back the page exactly as it was left, with its
// buttons still disabled. Put them back so the form can be used again.
window.addEventListener("pageshow", function () {
  document.querySelectorAll("form[data-busy]").forEach(function (form) {
    form.removeAttribute("data-busy");
    form.querySelectorAll("button[data-idle-label]").forEach(function (button) {
      button.textContent = button.getAttribute("data-idle-label");
      button.removeAttribute("data-idle-label");
      button.disabled = false;
    });
  });
});
