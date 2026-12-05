export type Appearance = "light" | "dark" | "system";

const KEY = "undercover-appearance";
const DARK = "(prefers-color-scheme: dark)";

export function appearance(): Appearance {
  const stored = localStorage.getItem(KEY);
  return stored === "light" || stored === "dark" ? stored : "system";
}

function apply(chosen: Appearance) {
  const dark =
    chosen === "dark" || (chosen === "system" && matchMedia(DARK).matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function setAppearance(chosen: Appearance) {
  localStorage.setItem(KEY, chosen);
  apply(chosen);
}

export function followAppearance(): () => void {
  apply(appearance());
  const media = matchMedia(DARK);
  const changed = () => {
    apply(appearance());
  };
  media.addEventListener("change", changed);
  return () => {
    media.removeEventListener("change", changed);
  };
}
