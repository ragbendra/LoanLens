// Small enhancements only: the upload form also works without this file.
(function () {
  "use strict";
  var root = document.documentElement;

  function inputs() {
    return Array.from(document.querySelectorAll("input[type=file]"));
  }

  function refreshStart() {
    var start = document.getElementById("start");
    if (!start) return;
    var missing = inputs()
      .filter(function (input) { return !input.files.length; })
      .map(function (input) { return input.closest("[data-slot]").dataset.slot; });
    start.disabled = missing.length > 0;
    document.getElementById("hint").textContent = missing.length
      ? "Choose " + missing.join(", ") + " to start."
      : "";
  }

  function showSelection(input) {
    var slot = input.closest("[data-slot]");
    var name = input.files.length ? input.files[0].name : "Drag and drop CSV";
    slot.querySelector("[data-filename]").textContent = name;
    var status = slot.querySelector("[id^=status-]");
    status.className = "badge border-line bg-subtle text-text";
    status.textContent = input.files.length ? "Selected" : "Empty";
    refreshStart();
  }

  document.addEventListener("click", function (event) {
    if (event.target.closest("#theme-toggle")) {
      var dark = root.classList.toggle("dark");
      try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch (e) {}
    }
  });

  document.addEventListener("change", function (event) {
    if (event.target.type === "file") showSelection(event.target);
  });

  ["dragover", "drop"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      var slot = event.target.closest && event.target.closest("[data-slot]");
      if (!slot) return;
      event.preventDefault();
      if (type !== "drop" || !event.dataTransfer.files.length) return;
      var one = new DataTransfer();
      one.items.add(event.dataTransfer.files[0]);
      var input = slot.querySelector("input[type=file]");
      input.files = one.files;
      showSelection(input);
    });
  });

  document.addEventListener("htmx:beforeRequest", function () {
    var error = document.getElementById("request-error");
    if (error) error.hidden = true;
  });
  ["htmx:sendError", "htmx:responseError"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      var error = document.getElementById("request-error");
      if (!error) return;
      var status = event.detail.xhr && event.detail.xhr.status;
      error.textContent = status === 429
        ? "Too many audits from here. Wait a while, then try again."
        : "That did not work. Check your connection and try again. If you were uploading a file " +
          "that you have edited since choosing it, choose it again.";
      error.hidden = false;
      error.scrollIntoView({ block: "nearest" });
    });
  });

  // A thin bar while something the visitor asked for is loading. Progress polling is silent.
  ["htmx:beforeRequest", "htmx:afterRequest"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      if (event.target.id === "progress") return;
      root.classList.toggle("loading", type === "htmx:beforeRequest");
    });
  });
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.detail.target.id === "feedback") {
      event.detail.target.scrollIntoView({ block: "nearest" });
    }
  });

  // Finding drawer: opens when filled, closes with the button or Escape, gives focus back.
  var opener = null;
  function closeDrawer() {
    var drawer = document.getElementById("drawer");
    if (!drawer || drawer.hidden) return;
    drawer.hidden = true;
    drawer.replaceChildren();
    if (opener && opener.isConnected) opener.focus();
  }
  document.addEventListener("click", function (event) {
    var link = event.target.closest('[hx-target="#drawer"]');
    if (link && !link.closest("#drawer")) opener = link;
    if (event.target.closest("[data-close]")) closeDrawer();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeDrawer();
  });
  document.addEventListener("htmx:afterSwap", function (event) {
    var drawer = event.detail.target;
    if (drawer.id !== "drawer") return;
    drawer.hidden = false;
    var heading = drawer.querySelector("h2");
    if (heading) heading.focus();
  });

  refreshStart();
})();
