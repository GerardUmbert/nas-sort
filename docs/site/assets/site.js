// Menú en móvil y aparición suave de los bloques. Sin dependencias.
document.documentElement.classList.add("js");

const header = document.querySelector(".site-header");
const toggle = document.getElementById("nav-toggle");
if (header && toggle) {
  toggle.addEventListener("click", () => {
    const open = header.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  });
}

const blocks = document.querySelectorAll(".reveal");
if ("IntersectionObserver" in window) {
  const seen = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        if (e.isIntersecting) {
          e.target.classList.add("shown");
          seen.unobserve(e.target);
        }
      }
    },
    { rootMargin: "0px 0px -40px 0px" },
  );
  blocks.forEach((b) => seen.observe(b));
} else {
  blocks.forEach((b) => b.classList.add("shown"));
}
