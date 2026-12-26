/** What the user can do about an application whose form stopped part way. */
import { useId, useState } from "react";
import { api } from "../api";
import type { FormState } from "../types";
import type { Notify } from "./Ui";

export function FormActions({
  id,
  company,
  state,
  pressed,
  onChanged,
  onFinish,
  running,
  notify,
}: {
  id: number;
  company: string;
  state: FormState;
  /** Submit was pressed before, so it may have arrived whatever the page said. */
  pressed: boolean;
  onChanged: () => void;
  onFinish: (applicationId: number, company: string, notReceived: boolean) => void;
  running: boolean;
  notify: Notify;
}) {
  const [busy, setBusy] = useState(false);
  const noteId = useId();

  async function act(action: "retry" | "submitted" | "skip", message: string, detail?: string) {
    setBusy(true);
    try {
      await api.formAction(id, action, action === "retry" && state === "unclear");
      notify("success", message, detail);
      onChanged();
    } catch (error) {
      notify("error", "That did not work", (error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const sent = () => void act("submitted", `${company} marked as applied`);
  return (
    <>
    {pressed && state !== "unclear" ? (
      <p id={noteId} className="mt-2 text-sm text-soft">
        Submit was pressed once already. Check your email for a confirmation before you send it again.
      </p>
    ) : null}
    <div className="acts mt-3">
      {state === "unclear" ? (
        <>
          <button type="button" className="btn" disabled={busy} onClick={sent}>
            It arrived
          </button>
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() =>
              void act("retry", "It is back in line")
            }
          >
            They never got it, try again
          </button>
        </>
      ) : (
        <>
          <button
            type="button"
            className="btn btn-main"
            disabled={busy || running}
            aria-describedby={pressed ? noteId : undefined}
            onClick={() => onFinish(id, company, pressed)}
          >
            {pressed ? "They never got it, finish in browser" : "Finish in browser"}
          </button>
          <button type="button" className="btn" disabled={busy} onClick={sent}>
            I already sent it
          </button>
        </>
      )}
      <button
        type="button"
        className="btn"
        disabled={busy}
        onClick={() => void act("skip", `${company} skipped`)}
      >
        Skip it
      </button>
    </div>
    </>
  );
}
