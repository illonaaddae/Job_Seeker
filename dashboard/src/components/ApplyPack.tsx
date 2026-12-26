/** Everything a form asks for, ready to copy, for a role applied to by hand. */
import { useEffect, useState } from "react";
import { api } from "../api";
import type { ApplyPack as Pack } from "../types";
import { Icon } from "./Icons";
import { Loading, type Notify } from "./Ui";

function CopyRow({ label, value, notify }: { label: string; value: string; notify: Notify }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      notify("error", "Your browser blocked copying", "Select the text and copy it by hand.");
    }
  }

  return (
    <li>
      <span className="grow">
        <small className="block">{label}</small>
        <span className="whitespace-pre-line wrap-anywhere">{value}</span>
      </span>
      <button type="button" className="btn" onClick={copy} aria-label={`Copy: ${label}`}>
        {copied ? "Copied" : "Copy"}
      </button>
    </li>
  );
}

export function ApplyPack({ jobId, notify }: { jobId: number; notify: Notify }) {
  const [pack, setPack] = useState<Pack | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let stale = false;
    api.applyPack(jobId).then(
      (result) => !stale && setPack(result),
      (problem: Error) => !stale && setError(problem.message),
    );
    return () => {
      stale = true;
    };
  }, [jobId]);

  if (error) return <p role="alert">{error}</p>;
  if (!pack) return <Loading rows={2} />;

  async function rewrite() {
    setBusy(true);
    try {
      const { answers } = await api.rebuildAnswers(jobId);
      setPack((current) => current && { ...current, answers });
      notify("success", "Answers rewritten for this job");
    } catch (problem) {
      notify("error", "Could not rewrite them", (problem as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <ul className="rows">
        {pack.fields.map((field) => (
          <CopyRow key={field.label} label={field.label} value={field.value} notify={notify} />
        ))}
        {pack.answers.map((answer) => (
          <CopyRow
            key={answer.key}
            label={answer.question}
            value={answer.answer}
            notify={notify}
          />
        ))}
      </ul>
      {pack.answers.length ? (
        <button type="button" className="btn" disabled={busy} onClick={rewrite}>
          <Icon name="run" size={18} />
          {busy ? "Rewriting" : "Rewrite the answers for this job"}
        </button>
      ) : null}
    </>
  );
}
