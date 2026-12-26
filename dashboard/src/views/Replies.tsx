import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Loading, LoadFailed, Mark, PageHead, Stale, Tag, type Notify } from "../components/Ui";
import { when } from "../lib/format";
import { href } from "../lib/router";
import { REPLY_KIND } from "../lib/stage";
import type { Reply } from "../types";

function Answer({
  reply,
  live,
  onDone,
  onFailed,
  notify,
}: {
  reply: Reply;
  live: boolean;
  onDone: () => void;
  /** The reply may have moved on, so look again. What was typed stays. */
  onFailed: () => void;
  notify: Notify;
}) {
  // Until something is typed, this follows the draft as it is written.
  const [typed, setText] = useState<string | null>(null);
  const text = typed ?? reply.draft_body;
  const unclear = reply.draft_status === "unclear";
  const [busy, setBusy] = useState(false);
  const field = `reply-${reply.id}`;

  async function act(work: () => Promise<unknown>, message: string) {
    setBusy(true);
    try {
      await work();
      notify("success", message);
      onDone();
    } catch (error) {
      notify("error", "That did not work", (error as Error).message);
      setBusy(false);
      onFailed();
    }
  }

  return (
    <>
      <label className="lab" htmlFor={field}>
        Your answer to {reply.from_addr}
      </label>
      <textarea
        id={field}
        className="field"
        rows={7}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      {unclear ? (
        <p className="mt-2 font-semibold text-(--wait)">
          This may already have been sent. Check your Sent folder before sending it again.
        </p>
      ) : null}
      {!live ? (
        <p className="mt-2 text-sm text-soft">
          Practice mode is on, so this cannot be sent from here yet.
        </p>
      ) : null}
      <div className="acts mt-3">
        <button
          type="button"
          className="btn btn-main"
          disabled={busy || !live || !text.trim()}
          onClick={() => void act(() => api.sendReply(reply.id, text, unclear), "Answer sent")}
        >
          {unclear ? "It was not sent, send it now" : "Send answer"}
        </button>
        <button
          type="button"
          className="btn"
          disabled={busy}
          onClick={() => void act(() => api.closeReply(reply.id), "Put away")}
        >
          {unclear ? "It was sent" : "I dealt with it"}
        </button>
      </div>
    </>
  );
}

export function Replies({
  version,
  live,
  onChanged,
  notify,
}: {
  version: number;
  live: boolean;
  onChanged: () => void;
  notify: Notify;
}) {
  const [replies, setReplies] = useState<Reply[] | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(
    () =>
      api.replies().then(
        (payload) => {
          setReplies(payload.replies);
          setError("");
        },
        (problem: Error) => setError(problem.message),
      ),
    [],
  );
  useEffect(() => {
    void load();
  }, [load, version]);

  const waiting = (reply: Reply) =>
    ["draft", "unclear"].includes(reply.draft_status) ||
    (["none", ""].includes(reply.draft_status) &&
      ["interested", "offer", "other"].includes(reply.classification));
  const sorted = [...(replies ?? [])].sort((a, b) => Number(waiting(b)) - Number(waiting(a)));

  return (
    <>
      <PageHead title="Replies">
        What companies wrote back. Nothing about pay, dates or offers is ever answered without you.
      </PageHead>
      <div className="stack">
        {error && replies ? <Stale detail={error} onRetry={() => void load()} /> : null}
        {error && !replies ? (
          <LoadFailed detail={error} onRetry={() => void load()} />
        ) : !replies ? (
          <Loading />
        ) : !sorted.length ? (
          <p className="card empty">
            No replies yet. Your inbox is read on every daily run, or press Run, then “Check for
            replies”.
          </p>
        ) : (
          sorted.map((reply) => {
            const kind = REPLY_KIND[reply.classification] ?? { label: "Message", dot: "--wait" };
            return (
              <article className="card" key={reply.id}>
                <div className="head">
                  <Mark name={reply.company_name || reply.from_addr} />
                  <div className="grow">
                    <h2>{reply.subject || "No subject"}</h2>
                    <small>
                      {[reply.company_name || reply.from_addr, reply.title, when(reply.received_at)]
                        .filter(Boolean)
                        .join(", ")}
                    </small>
                  </div>
                  <Tag dot={kind.dot}>{kind.label}</Tag>
                </div>
                <p className="mt-4 max-w-[75ch] whitespace-pre-line wrap-anywhere">
                  {reply.snippet}
                </p>
                {waiting(reply) ? (
                  <Answer
                    reply={reply}
                    live={live}
                    notify={notify}
                    onFailed={() => void load()}
                    onDone={() => {
                      void load();
                      onChanged();
                    }}
                  />
                ) : reply.draft_status === "sent" ? (
                  <>
                    <h3 className="mt-5">You answered, {when(reply.responded_at).toLowerCase()}</h3>
                    <p className="say mt-2">{reply.draft_body}</p>
                  </>
                ) : null}
                {reply.job_id ? (
                  <a className="link mt-2" href={href("replies", reply.job_id)}>
                    See the application
                  </a>
                ) : null}
              </article>
            );
          })
        )}
      </div>
    </>
  );
}
