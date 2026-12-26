import { useEffect, useState } from "react";
import { api } from "../api";
import { ListNews, Pager, usePages, type Listed } from "../components/Pager";
import { Loading, LoadFailed, Stale, PageHead, Tag } from "../components/Ui";
import { when } from "../lib/format";
import { STATUS_LABEL, stageOf } from "../lib/stage";
import type { Application } from "../types";

const ALWAYS = ["draft", "approved", "sent", "replied", "interview"];
const WHEN_ANY = ["offer", "rejected", "ghosted", "failed", "withdrawn"];

export function Applications({
  search,
  version,
  onOpen,
}: {
  search: string;
  version: number;
  onOpen: (jobId: number) => void;
}) {
  const [status, setStatus] = useState("");
  const pages = usePages();
  const { size, page, setPage } = pages;
  const [data, setData] = useState<
    ({ applications: Application[]; counts: Record<string, number> } & Listed) | null
  >(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stale = false;
    api.applications({ status, search, limit: size, offset: page * size }).then(
      (payload) => {
        if (stale) return;
        setData({ ...payload, start: page * size, shown: payload.applications.length });
        // The last row of the last page may have just moved on.
        if (page && !payload.applications.length) setPage(0);
        setError("");
      },
      (problem: Error) => !stale && setError(problem.message),
    );
    return () => {
      stale = true;
    };
  }, [status, search, size, page, setPage, version, attempt]);
  useEffect(() => setPage(0), [search, setPage]);

  const counts = data?.counts ?? {};
  const tabs = ["", ...ALWAYS, ...WHEN_ANY.filter((key) => counts[key])];
  const rows = data?.applications ?? [];

  return (
    <>
      <PageHead title="Applications">
        Everything you have applied to, with a copy of exactly what was sent.
      </PageHead>
      <div className="stack">
        <div className="tabs" role="group" aria-label="Filter by stage">
          {tabs.map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={status === key}
              onClick={() => {
                setStatus(key);
                setPage(0);
              }}
            >
              {key ? STATUS_LABEL(key) : "All"} {counts[key || "all"] ?? 0}
            </button>
          ))}
        </div>
        {error && data ? <Stale detail={error} onRetry={() => setAttempt((n) => n + 1)} /> : null}
        <ListNews data={data} what="Applications" />
        {error && !data ? (
          <LoadFailed detail={error} onRetry={() => setAttempt((n) => n + 1)} />
        ) : !data ? (
          <Loading />
        ) : !rows.length ? (
          <p className="card empty">
            {search
              ? "Nothing matches that."
              : status
                ? "None at this stage."
                : "No applications yet. Open a match and press “Write my application”."}
          </p>
        ) : (
          <section className="card">
            <table>
              <thead>
                <tr>
                  <th scope="col">Job</th>
                  <th scope="col">Stage</th>
                  <th scope="col">How</th>
                  <th scope="col">Score</th>
                  <th scope="col">Last change</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const stage = stageOf(row);
                  return (
                    <tr key={row.id}>
                      <td>
                        <button type="button" className="open" onClick={() => onOpen(row.job_id)}>
                          {row.job?.title ?? "Job no longer listed"}
                        </button>
                        <small className="block">{row.job?.company_name}</small>
                      </td>
                      <td>
                        <Tag dot={stage.dot}>{stage.label}</Tag>
                      </td>
                      <td className="wide">{row.channel === "email" ? "Email" : "Their form"}</td>
                      <td className="wide">{Math.round(row.job?.score ?? 0)}</td>
                      <td className="wide">{when(row.updated_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <Pager {...pages} total={data.total} shown={data.shown} what="Applications" />
          </section>
        )}
      </div>
    </>
  );
}
