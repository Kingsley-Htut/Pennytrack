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
