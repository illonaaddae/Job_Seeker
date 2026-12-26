import { useEffect } from "react";

export interface Toast {
  id: number;
  tone: "info" | "success" | "error";
  message: string;
  detail?: string;
  action?: { label: string; run: () => void };
}

/** Errors, and anything that can be undone, stay until they are dealt with. */
const stays = (toast: Toast) => toast.tone === "error" || Boolean(toast.action);

/** Adds one, letting go of older passing news but never of something that stays. */
export function addToast(current: Toast[], toast: Toast): Toast[] {
  const passing = current.filter((item) => !stays(item)).slice(-1);
  return [...current.filter((item) => stays(item) || passing.includes(item)), toast];
}

function Item({ toast, onDismiss }: { toast: Toast; onDismiss: (id: number) => void }) {
  const { id, action } = toast;
  const keep = stays(toast);
  useEffect(() => {
    if (keep) return;
    const timer = window.setTimeout(() => onDismiss(id), 8000);
    return () => window.clearTimeout(timer);
  }, [id, keep, onDismiss]);

  return (
    <div className="toast">
      <p>
        <b>{toast.message}</b>
        {toast.detail ? <span className="block text-sm">{toast.detail}</span> : null}
      </p>
      {action ? (
        <button
          type="button"
          onClick={() => {
            action.run();
            onDismiss(id);
          }}
        >
          {action.label}
        </button>
      ) : null}
      <button type="button" onClick={() => onDismiss(id)}>
        Close
      </button>
    </div>
  );
}

/** Shown inside the side panel while one is open, since the page behind is inert. */
export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  const items = (error: boolean) =>
    toasts
      .filter((toast) => (toast.tone === "error") === error)
      .map((toast) => <Item key={toast.id} toast={toast} onDismiss={onDismiss} />);
  return (
    <div className="toasts">
      <div role="alert" aria-atomic="false">
        {items(true)}
      </div>
      <div role="status" aria-atomic="false">
        {items(false)}
      </div>
    </div>
  );
}
