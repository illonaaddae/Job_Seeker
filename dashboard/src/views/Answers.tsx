import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { AnswerField, Question } from "../components/Question";
import { Loading, LoadFailed, PageHead, Stale, type Notify } from "../components/Ui";
import type { KeptAnswer, LongAnswer, OpenQuestion } from "../types";

function Editable({
  id,
  question,
  answer,
  kind,
  options = [],
  onSave,
  onForget,
  notify,
}: {
  id: string;
  question: string;
  answer: string;
  kind: string;
  options?: string[];
  onSave: (value: string) => Promise<unknown>;
  onForget?: () => Promise<unknown>;
  notify: Notify;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function act(work: () => Promise<unknown>, message: string) {
    setBusy(true);
    try {
      await work();
      setDraft(null);
      notify("success", message);
    } catch (error) {
      notify("error", "Could not save that", (error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (draft === null)
    return (
      <li className="wrap">
        <span className="grow">
          <b className="block">{question}</b>
          <span className="line-clamp-3 whitespace-pre-line wrap-anywhere">
            {answer || "Not answered yet"}
          </span>
        </span>
        <span className="acts">
          <button
            type="button"
            className="btn"
            onClick={() => setDraft(answer)}
            aria-label={`Change: ${question}`}
          >
            {answer ? "Change" : "Answer"}
          </button>
        </span>
      </li>
    );

  return (
    <li>
      <form
        className="grow"
        onSubmit={(event) => {
          event.preventDefault();
          void act(() => onSave(draft), "Saved. Used from the next application on.");
        }}
      >
        <h3 id={`${id}-label`}>{question}</h3>
        <div className="mt-2">
          <AnswerField id={id} kind={kind} options={options} value={draft} onChange={setDraft} />
        </div>
        <div className="acts mt-3">
          <button type="submit" className="btn btn-main" disabled={busy || !draft.trim()}>
            Save
          </button>
          <button type="button" className="btn" onClick={() => setDraft(null)}>
            Cancel
          </button>
          {onForget ? (
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => void act(onForget, "Forgotten. You will be asked next time.")}
            >
              Forget it, ask me each time
            </button>
          ) : null}
        </div>
      </form>
    </li>
  );
}

export function Answers({
  version,
  onChanged,
  notify,
}: {
  version: number;
  onChanged: () => void;
  notify: Notify;
}) {
  const [data, setData] = useState<{
    open: OpenQuestion[];
    kept: KeptAnswer[];
    long: LongAnswer[];
  } | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(
    () =>
      Promise.all([api.questions(), api.longAnswers()]).then(
        ([questions, long]) => {
          setData({ ...questions, long: long.answers });
          setError("");
        },
        (problem: Error) => setError(problem.message),
      ),
    [],
  );
  useEffect(() => {
    void load();
  }, [load, version]);

  return (
    <>
      <PageHead title="Your answers">
        Answer a question once and it is used on every form that asks it. A new question is always
        brought to you, never guessed.
      </PageHead>
      {error && !data ? (
        <LoadFailed detail={error} onRetry={() => void load()} />
      ) : !data ? (
        <Loading />
      ) : (
        <div className="stack">
          {error ? <Stale detail={error} onRetry={() => void load()} /> : null}
          {data.open.length ? (
            <section className="card">
              <h2>Waiting for you</h2>
              {data.open.map((question) => (
                <Question
                  key={question.id}
                  question={question}
                  notify={notify}
                  onAnswered={() => {
                    void load();
                    onChanged();
                  }}
                />
              ))}
            </section>
          ) : null}
          <section className="card">
            <h2>In your own words</h2>
            <p className="text-soft">
              The longer questions. Each one is fitted to the company before it is used.
            </p>
            <ul className="rows mt-2">
              {data.long.map((item) => (
                <Editable
                  key={item.key}
                  id={`long-${item.key}`}
                  question={item.question}
                  answer={item.answer}
                  kind="textarea"
                  notify={notify}
                  onSave={async (value) => {
                    await api.saveLongAnswer(item.key, value);
                    await load();
                  }}
                />
              ))}
            </ul>
          </section>
          <section className="card">
            <h2>Short answers you gave to forms</h2>
            {data.kept.length ? (
              <ul className="rows mt-2">
                {data.kept.map((item) => (
                  <Editable
                    key={item.key}
                    id={`kept-${item.id}`}
                    question={item.label}
                    answer={item.answer}
                    kind={item.kind === "checkbox" ? "text" : item.kind}
                    options={item.options}
                    notify={notify}
                    onSave={async (value) => {
                      await api.answerQuestion(item.id, value, true);
                      await load();
                    }}
                    onForget={async () => {
                      await api.forgetAnswer(item.key);
                      await load();
                    }}
                  />
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-soft">
                None yet. They collect here as companies ask, for example about visas or notice
                periods.
              </p>
            )}
          </section>
        </div>
      )}
    </>
  );
}
