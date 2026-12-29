// Choose the browser's own time zone while none is chosen yet. Without this file
// people choose it from the list themselves.
"use strict";

document.addEventListener("DOMContentLoaded", function () {
  var list = document.querySelector("[data-time-zone]");
  if (!list || list.value !== "") {
    return;
  }
  var name;
  try {
    name = Intl.DateTimeFormat().resolvedOptions().timeZone;
  } catch (error) {
    return;
  }
  // Some browsers use an older name of the same place, such as Asia/Calcutta.
  Array.prototype.some.call(list.options, function (option) {
    var older = (option.getAttribute("data-older") || "").split(" ");
    if (name && (option.value === name || older.indexOf(name) !== -1)) {
      option.selected = true;
      return true;
    }
    return false;
  });
});
