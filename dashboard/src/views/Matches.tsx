import { useEffect, useState } from "react";
import { api } from "../api";
import { JobPanel } from "../components/JobPanel";
import { ListNews, Pager, usePages, type Listed } from "../components/Pager";
import { Loading, LoadFailed, Mark, PageHead, Stale, type Notify } from "../components/Ui";
import { place } from "../lib/format";
import { href, useWide } from "../lib/router";
import type { Autopilot, Job } from "../types";

const TABS = [
  { key: "shortlisted", label: "To decide", empty: "No undecided matches. New ones appear after the next run." },
  { key: "drafted", label: "Written", empty: "No applications are written and waiting." },
  { key: "applied", label: "Applied", empty: "You have not applied to any of these yet." },
  { key: "rejected_by_me", label: "Not for me", empty: "You have not skipped any." },
  { key: "", label: "Everything", empty: "No jobs yet. Press Run, then “Find new jobs”." },
];

export function Matches({
  search,
  jobId,
  version,
  onOpen,
  onChanged,
  onFinish,
  running,
  pilot,
  notify,
}: {
  search: string;
  jobId: number | null;
  /** Goes up whenever the data behind the page may have changed. */
  version: number;
  onOpen: (jobId: number) => void;
  onChanged: () => void;
  onFinish: (applicationId: number, company: string, notReceived: boolean) => void;
  running: boolean;
  pilot: Autopilot | undefined;
  notify: Notify;
}) {
  const wide = useWide();
  const [tab, setTab] = useState("shortlisted");
  const pages = usePages();
  const { size, page, setPage } = pages;
  const [data, setData] = useState<({ jobs: Job[] } & Listed) | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  // A search looks everywhere, not only in the open tab.
  const status = search ? "" : tab;

  useEffect(() => {
    let stale = false;
    api.jobs({ status, search, limit: size, offset: page * size }).then(
      (payload) => {
        if (stale) return;
        setData({ ...payload, start: page * size, shown: payload.jobs.length });
        if (page && !payload.jobs.length) setPage(0);
        setError("");
      },
      (problem: Error) => !stale && setError(problem.message),
    );
    return () => {
      stale = true;
    };
  }, [status, search, size, page, setPage, version, attempt]);
  useEffect(() => setPage(0), [search, setPage]);

  const shown = data?.jobs ?? [];
  const current = jobId ?? shown[0]?.id ?? null;

  return (
    <>
      <PageHead title="Matches">
        {search
          ? `Everything that matches “${search}”.`
          : "Jobs scored against your profile, best first."}
      </PageHead>
      <div className="stack">
        {!search ? (
          <div className="tabs" role="group" aria-label="Which jobs to show">
            {TABS.map((item) => (
              <button
                key={item.key}
                type="button"
                aria-pressed={tab === item.key}
                onClick={() => {
                  setTab(item.key);
                  setPage(0);
                  setData(null);
                }}
              >
                {item.label}
              </button>
            ))}
          </div>
        ) : null}
        {error && data ? <Stale detail={error} onRetry={() => setAttempt((n) => n + 1)} /> : null}
        <ListNews data={data} what="Jobs" />
        {error && !data ? (
          <LoadFailed detail={error} onRetry={() => setAttempt((n) => n + 1)} />
        ) : !data ? (
          <Loading />
        ) : !shown.length ? (
          <p className="card empty">
            {search ? "Nothing matches that." : TABS.find((item) => item.key === tab)?.empty}
          </p>
        ) : (
          <div className="split">
            <section className="card p-3" aria-label="Jobs">
              {shown.map((job) => (
                <button
                  key={job.id}
                  type="button"
                  className="pick"
                  aria-pressed={wide ? job.id === current : undefined}
                  onClick={() => onOpen(job.id)}
                >
                  <Mark name={job.company_name} />
                  <span className="grow">
                    <b className="block">{job.title}</b>
                    <small className="block">
                      {[job.company_name, place(job)].filter(Boolean).join(", ")}
                    </small>
                  </span>
                  <span className="score">
                    <span className="sr-only">Score </span>
                    {Math.round(job.score)}
                  </span>
                </button>
              ))}
              <Pager {...pages} total={data.total} shown={data.shown} what="Jobs" />
            </section>
            {wide && current ? (
              <section
                className="card sticky top-[84px] max-h-[calc(100dvh-108px)] overflow-auto"
                aria-label="Selected job"
              >
                <JobPanel
                  key={current}
                  jobId={current}
                  onChanged={onChanged}
                  onWritten={() => onOpen(current)}
                  onFinish={onFinish}
                  running={running}
                  pilot={pilot}
                  notify={notify}
                />
              </section>
            ) : null}
          </div>
        )}
        {shown.length ? (
          <p className="text-sm text-soft">
            Missing something? Add it with “Add a job link”, or change what counts as a match in{" "}
            <a className="underline underline-offset-3" href={href("settings")}>
              your profile
            </a>
            .
          </p>
        ) : null}
      </div>
    </>
  );
}
