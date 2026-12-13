import { useId, type ReactNode } from "react";
import { ConcurrencyInput } from "./ConcurrencyInput";
import { ConfirmDialog } from "./ConfirmDialog";
import { Icon } from "./icons";
import type { Start } from "./useStart";

/** A page's main button, with the dialog that starts some of the agent's work. */
export function StartDialog<T>({
  start,
  button,
  title,
  confirm,
  body,
  children,
}: Readonly<{
  start: Start<T>;
  button: string;
  title: string;
  confirm: string;
  body: (concurrency: number) => T;
  children: ReactNode;
}>) {
  const form = useId();
  return (
    <>
      <button
        type="button"
        className="primary"
        onClick={() => {
          start.setOpen(true);
        }}
      >
        <Icon name="start" />
        {button}
      </button>
      <ConfirmDialog
        open={start.open}
        title={title}
        confirm={confirm}
        form={form}
        disabled={start.concurrency.value === null}
        onCancel={() => {
          start.setOpen(false);
        }}
      >
        <form
          id={form}
          className="start-form"
          aria-label={title}
          onSubmit={(event) => {
            event.preventDefault();
            start.submit(body);
          }}
        >
          <ConcurrencyInput concurrency={start.concurrency} />
          {children}
          {start.error && (
            <p className="error" role="alert">
              {start.error}
            </p>
          )}
        </form>
      </ConfirmDialog>
    </>
  );
}
