import { BusyButton } from "./BusyButton";
import type { Action } from "./useAction";

/** A row's button that opens its details under the table, with a word beside it when
 * they don't load. */
export function ShowDetail({
  version,
  busy,
  failed,
  onShow,
  children,
}: Readonly<
  Pick<Action<number>, "busy" | "failed"> & {
    version: number;
    onShow: (version: number) => void;
    children: string;
  }
>) {
  return (
    <>
      <BusyButton
        busy={busy === version}
        working="Loading"
        disabled={busy !== null}
        onClick={() => {
          onShow(version);
        }}
      >
        {children}
      </BusyButton>
      {failed?.what === version && (
        <div className="error small" role="alert">
          It didn&apos;t load. Try again.
        </div>
      )}
    </>
  );
}
