/** The side panel. A native dialog, so focus, Escape and the backdrop just work. */
import { useEffect, useRef, type ReactNode } from "react";
import { Icon } from "./Icons";

export function Panel({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const element = dialog.current;
    const opener = document.activeElement;
    element?.showModal();
    return () => {
      element?.close();
      // What opened it may be gone, for example a row that was just approved.
      const back = opener instanceof HTMLElement && opener.isConnected && opener !== document.body;
      (back ? opener : document.querySelector<HTMLElement>("main h1"))?.focus({ preventScroll: true });
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      className="panel"
      aria-labelledby="panel-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === dialog.current) onClose();
      }}
    >
      <div className="flex justify-end">
        <button type="button" className="btn-icon" onClick={onClose} aria-label="Close">
          <Icon name="close" />
        </button>
      </div>
      {children}
    </dialog>
  );
}
