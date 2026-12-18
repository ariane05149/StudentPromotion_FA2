/* Login page behaviour. Kept in a static file because the app's Content-Security-Policy (script-src 'self') blocks inline scripts. */
(function () {
  "use strict";
  var pw = document.getElementById("p"),
      eye = document.getElementById("pw-toggle"),
      caps = document.getElementById("caps"),
      form = document.getElementById("login-form"),
      go = document.getElementById("login-btn");

  if (eye && pw) eye.addEventListener("click", function () {
    var show = pw.type === "password";
    pw.type = show ? "text" : "password";
    eye.classList.toggle("show", show);
    eye.setAttribute("aria-pressed", String(show));
    eye.setAttribute("aria-label", show ? "Hide password" : "Show password");
    pw.focus();
  });

  function checkCaps(e) {
    if (caps && e.getModifierState) caps.hidden = !e.getModifierState("CapsLock");
  }
  if (pw && caps) {
    pw.addEventListener("keydown", checkCaps);
    pw.addEventListener("keyup", checkCaps);
    pw.addEventListener("blur", function () { caps.hidden = true; });
  }

  if (form && go) form.addEventListener("submit", function () {
    go.classList.add("loading");
    go.setAttribute("aria-busy", "true");
  });
  window.addEventListener("pageshow", function () {
    if (go) { go.classList.remove("loading"); go.removeAttribute("aria-busy"); }
  });
})();