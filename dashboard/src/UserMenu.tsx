import { useEffect, useRef, useState } from "react";
import type { Handler } from "./api";
import { signOut } from "./auth";
import { BusyButton } from "./BusyButton";
import { Icon } from "./icons";
import { appearance, setAppearance, type Appearance } from "./theme";
import { useAction } from "./useAction";

const APPEARANCES: [Appearance, string][] = [
  ["light", "Light"],
  ["dark", "Dark"],
  ["system", "Same as the computer"],
];

function AppearanceChoice() {
  const [chosen, setChosen] = useState(appearance);
  return (
    <fieldset>
      <legend>Appearance</legend>
      {APPEARANCES.map(([value, word]) => (
        <label key={value}>
          <input
            type="radio"
            name="appearance"
            checked={chosen === value}
            onChange={() => {
              setChosen(value);
              setAppearance(value);
            }}
          />
          {word}
        </label>
      ))}
    </fieldset>
  );
}

function initials(name: string): string {
  return name
    .split(" ")
    .map((word) => word.charAt(0))
    .join("");
}

/** Who is signed in, over their settings, the appearance and signing out. */
export function UserMenu({ handler }: Readonly<{ handler: Handler }>) {
  const [open, setOpen] = useState(false);
  const { busy, send } = useAction();
  const menu = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!menu.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  return (
    <div className="user-menu" ref={menu}>
      <button
        ref={button}
        type="button"
        className="quiet"
        aria-expanded={open}
        aria-label={`Menu for ${handler.name}`}
        onClick={() => {
          setOpen(!open);
        }}
      >
        <span className="avatar" aria-hidden="true">
          {initials(handler.name)}
        </span>
        <span className="user-name">{handler.name}</span>
        <Icon name="expand" />
      </button>
      {open && (
        <div className="user-menu-panel">
          <p>
            <strong>{handler.name}</strong>
            <span className="muted">{handler.role}</span>
          </p>
          <a href="#/settings">
            <Icon name="settings" /> Settings
          </a>
          <AppearanceChoice />
          <BusyButton
            icon="sign_out"
            busy={busy !== null}
            working="Signing out"
            onClick={() => {
              send("sign_out", signOut);
            }}
          >
            Sign out
          </BusyButton>
        </div>
      )}
    </div>
  );
}
