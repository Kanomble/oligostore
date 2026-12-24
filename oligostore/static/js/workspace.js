(() => {
  const menu = document.getElementById("os-menu");
  const rail = document.getElementById("workspace-rail");
  if (!menu || !rail) return;
  const wide = matchMedia("(min-width: 1001px)");
  function toggle(open) {
    document.body.classList.toggle("os-expanded", open);
    menu.setAttribute("aria-expanded", String(open));
  }
  toggle(wide.matches);
  wide.addEventListener("change", () => toggle(wide.matches));
  menu.addEventListener("click", () => toggle(menu.getAttribute("aria-expanded") !== "true"));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !wide.matches) toggle(false);
    if (event.key === "/" && !event.target.matches("input,textarea,select,[contenteditable]")) {
      event.preventDefault();
      document.getElementById("os-find").focus();
    }
  });
  rail.querySelectorAll("details").forEach(section => {
    const key = "workspace:" + section.dataset.rail;
    try {
      if (sessionStorage.getItem(key) !== null) section.open = sessionStorage.getItem(key) === "1";
      section.addEventListener("toggle", () => sessionStorage.setItem(key, section.open ? "1" : "0"));
    } catch { /* Navigation still works without browser storage. */ }
  });
})();
