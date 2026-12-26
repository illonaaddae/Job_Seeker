/** One question from a company's form, answered here and sent on. */
import { useId, useState } from "react";
import { api } from "../api";
import { plural } from "../lib/format";
import type { OpenQuestion } from "../types";
import type { Notify } from "./Ui";

/** The right control for the kind of question the form asked. */
export function AnswerField({
  id,
  kind,
  options,
  value,
  onChange,
}: {
  id: string;
  kind: string;
  options: string[];
  value: string;
  onChange: (value: string) => void;
}) {
  if (kind === "checkboxes") {
    const chosen = value ? value.split("\n") : [];
    return (
      <div role="group" aria-labelledby={`${id}-label`}>
        {options.map((option) => (
          <label key={option} className="chk">
            <input
              type="checkbox"
              checked={chosen.includes(option)}
              onChange={(event) =>
                onChange(
                  options
                    .filter((o) => (o === option ? event.target.checked : chosen.includes(o)))
                    .join("\n"),
                )
              }
            />
            {option}
          </label>
        ))}
      </div>
    );
  }
  if (options.length > 6) {
    return (
      <select
        id={id}
        className="field"
        value={value}
        aria-labelledby={`${id}-label`}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">Choose one</option>
        {options.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
    );
  }
  if (options.length) {
    return (
      <div role="radiogroup" aria-labelledby={`${id}-label`}>
        {options.map((option) => (
          <label key={option} className="chk">
            <input
              type="radio"
              name={id}
              checked={value === option}
              onChange={() => onChange(option)}
            />
            {option}
          </label>
        ))}
      </div>
    );
  }
  if (kind === "textarea") {
    return (
      <textarea
        id={id}
        className="field"
        rows={5}
        value={value}
        aria-labelledby={`${id}-label`}
        onChange={(event) => onChange(event.target.value)}
      />
    );
  }
  const type = ["number", "date", "url", "email", "tel"].includes(kind) ? kind : "text";
  return (
    <input
      id={id}
      type={type}
      className="field"
      value={value}
      aria-labelledby={`${id}-label`}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

function asked(question: OpenQuestion): string {
  const names = [...new Set(question.for.map((entry) => entry.company))];
  if (names.length <= 2) return `Asked by ${names.join(" and ")}.`;
  return `Asked by ${names[0]}, ${names[1]} and ${plural(names.length - 2, "other")}.`;
}

export function Question({
  question,
  onAnswered,
  notify,
}: {
  question: OpenQuestion;
  onAnswered: () => void;
  notify: Notify;
}) {
  const id = useId();
  const [value, setValue] = useState("");
  const [reuse, setReuse] = useState(question.reusable);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const consent = question.kind === "checkbox" && question.options.length <= 1;

  async function save(answer: string) {
    setBusy(true);
    setError("");
    try {
      const { released } = await api.answerQuestion(question.id, answer, reuse);
      notify(
        "success",
        "Saved",
        released ? `${plural(released, "application")} ${released === 1 ? "has" : "have"} every answer now.` : undefined,
      );
      onAnswered();
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <form
      className="need"
      onSubmit={(event) => {
        event.preventDefault();
        void save(value);
      }}
    >
      <h3 id={`${id}-label`} className="text-[17px]">
        {question.label}
      </h3>
      <small>{asked(question)}</small>
      <div className="mt-3 max-w-xl">
        {consent ? (
          question.options[0] && question.options[0] !== question.label ? (
            <p className="say">{question.options[0]}</p>
          ) : null
        ) : (
          <AnswerField
            id={id}
            kind={question.kind}
            options={question.options}
            value={value}
            onChange={setValue}
          />
        )}
        {question.reusable ? (
          <label className="chk">
            <input
              type="checkbox"
              checked={reuse}
              onChange={(event) => setReuse(event.target.checked)}
            />
            Use this whenever a form asks
          </label>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="mt-1 font-semibold text-bad">
          {error}
        </p>
      ) : null}
      <div className="acts mt-3">
        {consent ? (
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => void save(question.options[0] ?? question.label)}
          >
            Yes, tick this box
          </button>
        ) : (
          <button type="submit" className="btn" disabled={busy || !value.trim()}>
            Save answer
          </button>
        )}
        <a className="link" href={`#/today/${question.for[0]?.job_id}`}>
          See the job
        </a>
      </div>
    </form>
  );
}
