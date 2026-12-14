import type { ComponentProps } from "react";
import { Icon, type IconName } from "./icons";

/** A button whose click waits for the backend. While it waits it can't be clicked,
 * a spinner takes the icon's place, and its label says what is happening. */
export function BusyButton({
  busy,
  working,
  icon,
  type = "button",
  disabled = false,
  children,
  ...button
}: Readonly<
  ComponentProps<"button"> & {
    busy: boolean;
    /** What is happening, such as "Signing off". */
    working: string;
    icon?: IconName;
  }
>) {
  return (
    <button
      {...button}
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
    >
      {busy && <span className="spinner" aria-hidden="true" />}
      {!busy && icon && <Icon name={icon} />}
      {busy ? working : children}
    </button>
  );
}
