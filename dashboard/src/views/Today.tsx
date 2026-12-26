import { useState } from "react";
import { api } from "../api";
import { FormActions } from "../components/FormActions";
import { Question } from "../components/Question";
import { Mark, PageHead, type Notify } from "../components/Ui";
import { plural, sentences, when } from "../lib/format";
import { href } from "../lib/router";
import { goesOut } from "../lib/stage";
import type { Autopilot, Reply, Stats, Today as TodayData, TodayRow } from "../types";

export function waitingCount(data: TodayData): number {
  return data.questions.length + data.forms_total + data.drafts_total + data.replies_total;
}

const Go = ({ jobId, label, children }: { jobId: number; label: string; children: string }) => (
  <a className="btn" href={href("today", jobId)} aria-label={label}>
    {children}
  </a>
);

function DraftRow({
  row,
  pilot,
  onChanged,
  notify,
}: {
  row: TodayRow;
  pilot: Autopilot;
  onChanged: () => void;
  notify: Notify;
}) {
  const [busy, setBusy] = useState(false);
  async function approve() {
    setBusy(true);
    try {
      await api.approve(row.id);
      notify("success", "Approved", `${row.company_name}. ${goesOut(pilot, row.channel)}`);
      onChanged();
    } catch (error) {
      notify("error", "Could not approve it", (error as Error).message);
      setBusy(false);
    }
  }
  return (
    <li className="wrap">
      <Mark name={row.company_name} />
      <span className="grow">
        <b className="block">{row.title}</b>
        <small>
          {row.company_name}, scored {Math.round(row.score)}
        </small>
      </span>
      <span className="acts">
        <Go jobId={row.job_id} label={`Read the application to ${row.company_name}`}>
          Read it
        </Go>
        <button
          type="button"
          className="btn"
          disabled={busy}
          onClick={approve}
          aria-label={`Approve the application to ${row.company_name}`}
        >
          Approve
        </button>
      </span>
    </li>
  );
}

function ReplyNeed({ reply }: { reply: Reply }) {
  return (
    <div className="need">
      <h3 className="text-[17px]">{reply.company_name || reply.from_addr} wrote back</h3>
      <small>{reply.subject}</small>
      <div className="acts mt-3">
        <a className="btn" href={href("replies")}>
          Read and answer
        </a>
      </div>
    </div>
  );
}

function LastRun({ data }: { data: TodayData }) {
  const last = data.autopilot.last_run;
  if (!last || last.found === undefined)
    return (
      <section className="card">
        <h2>The daily run</h2>
        <p className="mt-1 text-soft">
          It finds new jobs, writes to the best ones, applies, and reads your replies. Press Run,
          then “{data.autopilot.email_live ? "Run everything now" : "Do a practice run"}”, to see
          it work.
        </p>
      </section>
    );
  const steps: [string, number, string, string][] = [
    ["Found", last.found, "new jobs", ""],
    ["Good fit", last.fits ?? 0, "worth applying to", ""],
    ["Applied", last.applied ?? 0, last.live ? "without you" : "practice, nothing sent", "go"],
    ["Waiting", waitingCount(data), waitingCount(data) === 1 ? "needs you" : "need you", "ask"],
  ];
  return (
    <section className="card">
      <div className="head">
        <h2>The last run</h2>
        <small className="ml-auto">{when(last.at)}</small>
      </div>
      <ol className="run">
        {steps.map(([name, count, note, tone]) => (
          <li key={name} className={tone}>
            <small>{name}</small>
            <b>{count}</b>
            <span>{note}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function Today({
  data,
  stats,
  onChanged,
  onFinish,
  running,
  notify,
}: {
  data: TodayData;
  stats: Stats | null;
  onChanged: () => void;
  onFinish: (applicationId: number, company: string, notReceived: boolean) => void;
  running: boolean;
  notify: Notify;
}) {
  const waiting = waitingCount(data);
  const sent = data.sent_total;
  const week = data.week.reduce((total, day) => total + day.n, 0);
  const { autopilot } = data;
  const byStatus = stats?.applications_by_status ?? {};
  const title = sent
    ? `${plural(sent, "application")} went out today`
    : waiting
      ? `${plural(waiting, "thing")} ${waiting === 1 ? "needs" : "need"} you`
      : "Nothing needs you";

  return (
    <>
      <PageHead title={title}>
        {new Date().toLocaleDateString("en-GB", {
          weekday: "long",
          day: "numeric",
          month: "long",
        })}
        .{" "}
        {sent && waiting
          ? `${plural(waiting, "thing")} ${waiting === 1 ? "needs" : "need"} you. `
          : ""}
        {data.queued
          ? `${plural(data.queued, "application")} ${data.queued === 1 ? "is" : "are"} approved.`
          : ""}
      </PageHead>
      <div className="stack">
        {!autopilot.email_live ? (
          <section className="card head">
            <div className="grow basis-72">
              <h2>Practice mode is on</h2>
              <p className="text-soft">Everything works, but nothing is sent to any company.</p>
            </div>
            <a className="btn" href={href("autopilot")}>
              How to go live
            </a>
          </section>
        ) : null}
        {autopilot.ai.on && !autopilot.ai.service ? (
          <section className="card head">
            <div className="grow basis-72">
              <h2>AI writing has stopped</h2>
              <p className="text-soft">
                New applications use templates until your credit or key is sorted out.
              </p>
            </div>
            <a className="btn" href={href("credit")}>
              Check AI credit
            </a>
          </section>
        ) : null}
        <LastRun data={data} />
        <div className="two">
          <section className="card">
            <h2>Needs you</h2>
            {data.questions.map((question) => (
              <Question
                key={question.id}
                question={question}
                onAnswered={onChanged}
                notify={notify}
              />
            ))}
            {data.forms.map((row) => (
              <div className="need" key={row.id}>
                <h3 className="text-[17px]">
                  {row.form_state === "unclear"
                    ? `Did ${row.company_name} get your application?`
                    : `Finish the form for ${row.company_name}`}
                </h3>
                <small>
                  {sentences(row.title, row.form_note)}
                </small>
                <FormActions
                  id={row.id}
                  company={row.company_name}
                  state={row.form_state}
                  pressed={Boolean(row.pressed_at)}
                  onChanged={onChanged}
                  onFinish={onFinish}
                  running={running}
                  notify={notify}
                />
              </div>
            ))}
            {data.forms_total > data.forms.length ? (
              <p className="need">
                <a className="link" href={href("applications")}>
                  {plural(data.forms_total - data.forms.length, "more form")} in Applications
                </a>
              </p>
            ) : null}
            {data.replies.map((reply) => (
              <ReplyNeed key={reply.id} reply={reply} />
            ))}
            {data.replies_total > data.replies.length ? (
              <p className="need">
                <a className="link" href={href("replies")}>
                  See all {data.replies_total} in Replies
                </a>
              </p>
            ) : null}
            {data.drafts_total ? (
              <div className="need">
                <h3 className="text-[17px]">
                  {plural(data.drafts_total, "application")}{" "}
                  {data.drafts_total === 1 ? "is" : "are"} waiting for your yes
                </h3>
                <ul className="rows">
                  {data.drafts.map((row) => (
                    <DraftRow key={row.id} row={row} pilot={autopilot} onChanged={onChanged} notify={notify} />
                  ))}
                </ul>
                {data.drafts_total > data.drafts.length ? (
                  <a className="link" href={href("applications")}>
                    See all {data.drafts_total}
                  </a>
                ) : null}
              </div>
            ) : null}
            {!waiting ? <p className="empty">All done. Nothing is waiting for you.</p> : null}
          </section>
          <div className="stack mt-0">
            <section className="card">
              <h2>So far</h2>
              <ul className="rows">
                {(
                  [
                    ["Applied this week", week],
                    ["Applied in total", stats?.sent ?? 0],
                    ["Wrote back", stats?.replied ?? 0],
                    ["Interviews and offers", (byStatus.interview ?? 0) + (byStatus.offer ?? 0)],
                  ] as [string, number][]
                ).map(([name, count]) => (
                  <li key={name}>
                    <span className="grow">{name}</span>
                    <b>{count}</b>
                  </li>
                ))}
              </ul>
            </section>
            <section className="card">
              <h2>Sent today</h2>
              {sent ? (
                <ul className="rows">
                  {data.sent.map((row) => (
                    <li key={row.id}>
                      <Mark name={row.company_name} />
                      <span className="grow">
                        <a className="font-semibold underline underline-offset-3" href={href("today", row.job_id)}>
                          {row.title}
                        </a>
                        <small className="block">{row.company_name}</small>
                      </span>
                    </li>
                  ))}
                  {sent > data.sent.length ? (
                    <li>
                      <a className="link" href={href("applications")}>
                        See all {sent}
                      </a>
                    </li>
                  ) : null}
                </ul>
              ) : (
                <p className="mt-1 text-soft">Nothing yet today.</p>
              )}
            </section>
          </div>
        </div>
      </div>
    </>
  );
}
