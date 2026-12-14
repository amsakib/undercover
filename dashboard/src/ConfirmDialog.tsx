import { useEffect, useId, useRef, type ReactNode } from "react";
import { BusyButton } from "./BusyButton";

/** Escape closes a dialog in some browsers even when its cancel event is refused, so
 * refuse the key itself. */
function useNoEscape(refused: boolean) {
  useEffect(() => {
    if (!refused) return;
    const refuse = (event: KeyboardEvent) => {
      if (event.key === "Escape") event.preventDefault();
    };
    document.addEventListener("keydown", refuse);
    return () => {
      document.removeEventListener("keydown", refuse);
    };
  }, [refused]);
}

/** Asks before something is done. Whoever opens it closes it once that has worked, so
 * it stays open while the request is on its way, and says why if it fails. */
export function ConfirmDialog({
  open,
  title,
  confirm,
  working,
  busy,
  problem,
  danger = false,
  disabled = false,
  form,
  onConfirm,
  onCancel,
  children,
}: Readonly<{
  open: boolean;
  title: string;
  confirm: string;
  /** What the button says while the request is on its way. */
  working: string;
  busy: boolean;
  problem: string | undefined;
  danger?: boolean;
  disabled?: boolean;
  /** The id of a form among the children, which confirming submits. */
  form?: string;
  onConfirm?: () => void;
  onCancel: () => void;
  children: ReactNode;
}>) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useNoEscape(busy);

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) element.showModal();
    if (!open && element.open) element.close();
  }, [open]);

  return (
    <dialog
      ref={dialog}
      className="confirm"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <h2 id={titleId}>{title}</h2>
      <div className="confirm-body">{children}</div>
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      <div className="actions">
        <button type="button" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
        <BusyButton
          type={form ? "submit" : "button"}
          form={form}
          className={danger ? "danger" : "primary"}
          busy={busy}
          working={working}
          disabled={disabled}
          onClick={onConfirm}
        >
          {confirm}
        </BusyButton>
      </div>
    </dialog>
  );
}
