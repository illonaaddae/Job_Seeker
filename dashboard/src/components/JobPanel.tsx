/** One job, top to bottom: why it fits, what was written, what happens next. */
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { place, sentences, when } from "../lib/format";
import { STATUS_LABEL, goesOut, stageOf } from "../lib/stage";
import type { Application, Autopilot, Contact, Job } from "../types";
import { ApplyPack } from "./ApplyPack";
import { FormActions } from "./FormActions";
import { Select } from "./Select";
import { Icon } from "./Icons";
import { Facts, Fold, Loading, LoadFailed, Mark, Stale, Tag, type Notify } from "./Ui";

/** The scorer's own parts and their ceilings (WEIGHTS in scoring.py). */
const PARTS: [string, string, number][] = [
  ["title", "Job title", 26],
  ["skills", "Skills", 30],
  ["seniority", "Level", 18],
  ["location", "Location", 14],
  ["freshness", "How new", 6],
  ["signal", "Detail", 6],
];

const LATER = ["replied", "interview", "offer", "rejected", "ghosted"];

function receiptRows(application: Application): [string, string][] {
  try {
    const rows = JSON.parse(application.form_receipt || "[]") as {
      question: string;
      answer: string;
    }[];
    return rows.map((row) => [row.question, row.answer]);
  } catch {
    return [];
  }
}

export function JobPanel({
  jobId,
  onChanged,
  onWritten,
  onFinish,
  running,
  pilot,
  notify,
}: {
  jobId: number;
  onChanged: () => void;
  /** Keeps this job open when writing moves it to another list. */
  onWritten?: () => void;
  onFinish: (applicationId: number, company: string, notReceived: boolean) => void;
  running: boolean;
  pilot: Autopilot | undefined;
  notify: Notify;
}) {
  const [data, setData] = useState<{
    job: Job;
    application: Application | null;
    contacts: Contact[];
  } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(
    () =>
      api.job(jobId).then(
        (payload) => {
          setError("");
          setData(payload);
        },
        (problem: Error) => setError(problem.message),
      ),
    [jobId],
  );
  // `running` is here so the page catches up when a run ends.
  useEffect(() => {
    void load();
  }, [load, running]);

  if (error && !data)
    return (
      <>
        <h2 id="panel-title" className="sr-only">
          Job
        </h2>
        <LoadFailed detail={error} onRetry={() => void load()} />
      </>
    );
  if (!data)
    return (
      <>
        <h2 id="panel-title" className="sr-only">
          Loading the job
        </h2>
        <Loading rows={3} />
      </>
    );

  const { job, application, contacts } = data;
  const parts = job.score_breakdown ?? {};
  const stage = application ? stageOf(application) : null;
  const byEmail = application?.channel === "email";
  const open = !application || ["draft", "failed"].includes(application.status);
  const portalOpen =
    application?.channel === "portal" && ["draft", "approved"].includes(application.status);

  async function act(name: string, work: () => Promise<unknown>) {
    setBusy(name);
    try {
      await work();
      await load();
      onChanged();
    } catch (problem) {
      notify("error", "That did not work", (problem as Error).message);
    } finally {
      setBusy("");
    }
  }

  const write = () =>
    act("write", async () => {
      await api.draftJob(job.id);
      onWritten?.();
      notify("success", "Written", "Have a read before you approve it.");
    });

  const approve = () =>
    act("approve", async () => {
      if (!application) return;
      await api.approve(application.id);
      notify("success", "Approved", goesOut(pilot, application.channel));
    });

  const setJob = (status: string) => api.setJobStatus(job.id, status);
  const skip = () =>
    act("skip", async () => {
      const before = job.status;
      await setJob("rejected_by_me");
      if (application) await api.setApplicationStatus(application.id, "withdrawn");
      notify("info", `${job.company_name} skipped`, undefined, {
        label: "Undo",
        run: () =>
          void act("undo", async () => {
            await setJob(before);
            if (application) await api.setApplicationStatus(application.id, application.status);
          }),
      });
    });

  const documents = application
    ? ([
        ["Your CV for this job", application.cv_path, `/api/files/cv/${application.id}`],
        ["Cover letter", application.cover_letter_path, `/api/files/letter/${application.id}`],
      ].filter(([, path]) => path) as [string, string, string][])
    : [];
  const receipt = application ? receiptRows(application) : [];

  return (
    <article>
      {error ? <Stale detail={error} onRetry={() => void load()} /> : null}
      <div className="head">
        <Mark name={job.company_name} />
        <div className="grow">
          <h2 id="panel-title">{job.title}</h2>
          <small>{[job.company_name, place(job)].filter(Boolean).join(", ")}</small>
        </div>
      </div>

      {application && stage ? (
        <section className="mt-5">
          <Tag dot={stage.dot}>{stage.label}</Tag>
          <p className="mt-1">
            {application.status === "approved" ? sentences(application.form_note) : ""}{" "}
            {stage.next || goesOut(pilot, application.channel)}
          </p>
          {application.status === "approved" && application.form_state === "questions" ? (
            <a className="link" href="#/today">
              Answer it on Today
            </a>
          ) : null}
          {application.status === "approved" &&
          ["needs_you", "unclear"].includes(application.form_state) ? (
            <FormActions
              id={application.id}
              company={job.company_name}
              state={application.form_state}
              pressed={Boolean(application.pressed_at)}
              running={running}
              notify={notify}
              onFinish={onFinish}
              onChanged={() => {
                void load();
                onChanged();
              }}
            />
          ) : null}
          {application.status === "sent" || LATER.includes(application.status) ? (
            <div className="mt-3 flex items-center gap-3">
              <span id="update-label" className="font-semibold">
                Update
              </span>
              <Select
                className="max-w-64"
                value={application.status}
                labelledBy="update-label"
                busy={Boolean(busy)}
                options={["sent", ...LATER].map((status) => ({
                  value: status,
                  label: STATUS_LABEL(status),
                }))}
                onChange={(status) =>
                  void act("status", () => api.setApplicationStatus(application.id, status))
                }
              />
            </div>
          ) : null}
        </section>
      ) : null}

      <p className="say mt-5">
        <b>{Math.round(job.score)} out of 100. </b>
        {sentences(...((parts.blockers?.length ? parts.blockers : parts.reasons) ?? [])) ||
          "Not scored yet."}
      </p>

      {open && job.status !== "rejected_by_me" ? (
        <div className="acts mt-4">
          {application ? (
            <button
              type="button"
              className="btn btn-main"
              disabled={Boolean(busy)}
              onClick={approve}
            >
              Approve it to go out
            </button>
          ) : (
            <button type="button" className="btn btn-main" disabled={Boolean(busy)} onClick={write}>
              {busy === "write" ? "Writing it" : "Write my application"}
            </button>
          )}
          <button type="button" className="btn" disabled={Boolean(busy)} onClick={skip}>
            Not for me
          </button>
          {application ? (
            <button type="button" className="btn" disabled={Boolean(busy)} onClick={write}>
              {busy === "write" ? "Writing it" : "Write it again"}
            </button>
          ) : null}
        </div>
      ) : null}
      {job.status === "rejected_by_me" ? (
        <button
          type="button"
          className="btn mt-4"
          disabled={Boolean(busy)}
          onClick={() => void act("restore", () => setJob("shortlisted"))}
        >
          Put it back in Matches
        </button>
      ) : null}

      {application ? (
        <section className="mt-7">
          <h3>{byEmail ? "The email" : "The letter"}</h3>
          {application.notes && application.status === "draft" ? (
            <p className="mt-2 font-semibold text-(--wait)">Worth a look: {application.notes}</p>
          ) : null}
          <div className="say mt-2">
            {byEmail ? <b className="mb-2 block">{application.subject}</b> : null}
            {application.body}
          </div>
          <div className="acts mt-3">
            {documents.map(([label, , url]) => (
              <a key={label} className="btn" href={url} download>
                <Icon name="file" size={18} />
                {label}
              </a>
            ))}
          </div>
        </section>
      ) : null}

      <section className="mt-7">
        <h3>How the score adds up</h3>
        <ul className="sig mt-2">
          {PARTS.map(([key, label, max]) => {
            const value = parts.signals?.[key] ?? 0;
            return (
              <li key={key}>
                <span>{label}</span>
                <span className="bar" aria-hidden="true">
                  <i style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />
                </span>
                <span className="text-right">
                  {Math.round(value)} of {max}
                </span>
              </li>
            );
          })}
        </ul>
      </section>

      <div className="mt-7">
        <Facts
          rows={[
            ["They ask for, and you have", parts.matched_skills?.join(", ") || "Nothing matched"],
            ["They ask for, not on your CV", parts.missing_skills?.join(", ") || "Nothing missing"],
            ...(job.salary ? ([["Pay", job.salary]] as [string, string][]) : []),
            ...(byEmail
              ? ([["Goes to", application?.recipient_email ?? ""]] as [string, string][])
              : []),
            ...(when(job.posted_at) ? ([["Posted", when(job.posted_at)]] as [string, string][]) : []),
            ...(application?.sent_at
              ? ([["Applied", when(application.sent_at)]] as [string, string][])
              : []),
          ]}
        />
      </div>

      <div className="mt-4">
        {receipt.length || application?.form_shot ? (
          <Fold title="What was put in their form">
            <Facts rows={receipt} />
            {application?.form_shot ? (
              <a
                className="link"
                href={`/api/files/receipt/${application.id}`}
                target="_blank"
                rel="noreferrer"
              >
                Open the picture of the filled form
              </a>
            ) : null}
          </Fold>
        ) : null}
        {portalOpen ? (
          <Fold title="Apply by hand instead">
            <ApplyPack jobId={job.id} notify={notify} />
          </Fold>
        ) : null}
        {contacts.length ? (
          <Fold title="People at this company">
            <Facts
              rows={contacts.map((contact) => [
                [contact.name, contact.title].filter(Boolean).join(", ") || "Address",
                contact.email,
              ])}
            />
          </Fold>
        ) : null}
        <Fold title="The job post">
          {/^https?:/.test(job.url) ? (
            <a className="link" href={job.url} target="_blank" rel="noreferrer">
              Open the original
              <Icon name="link" size={18} />
            </a>
          ) : null}
          <p className="whitespace-pre-line wrap-anywhere">
            {job.description || "The post had no description."}
          </p>
        </Fold>
      </div>
    </article>
  );
}
