/** A password input that can be shown. It hides itself again after 15 seconds. */
import { useEffect, useId, useState } from "react";
import { Icon } from "./Icons";

export function PasswordField({
  label,
  value,
  onChange,
  autoComplete = "current-password",
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete?: string;
}) {
  const id = useId();
  const [shown, setShown] = useState(false);

  useEffect(() => {
    if (!shown) return;
    const timer = window.setTimeout(() => setShown(false), 15000);
    return () => window.clearTimeout(timer);
  }, [shown]);

  return (
    <div>
      <label className="lab" htmlFor={id}>
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          type={shown ? "text" : "password"}
          autoComplete={autoComplete}
          className="field pr-14"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          type="button"
          className="btn-icon absolute top-px right-px"
          onClick={() => setShown((current) => !current)}
          aria-label={shown ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
        >
          <Icon name={shown ? "hidden" : "eye"} />
        </button>
      </div>
    </div>
  );
}
