import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { JobPanel } from "./components/JobPanel";
import { Panel } from "./components/Panel";
import { AddJob, Sidebar, TabBar, TopBar, type Task } from "./components/Shell";
import { addToast, Toasts, type Toast } from "./components/Toasts";
import { Loading, LoadFailed, type Notify } from "./components/Ui";
import { useFocusKeeper } from "./lib/focus";
import { useRoute, useWide } from "./lib/router";
import { applyTheme, currentTheme } from "./lib/theme";
import type { Autopilot as Pilot, StageResult, Stats, Today as TodayData } from "./types";
import { Answers } from "./views/Answers";
import { Applications } from "./views/Applications";
import { Autopilot } from "./views/Autopilot";
import { Credit } from "./views/Credit";
import { Matches } from "./views/Matches";
import { Replies } from "./views/Replies";
import { Settings } from "./views/Settings";
import { Today, waitingCount } from "./views/Today";

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** "7 found, 3 drafted", leaving out the zeros. */
function summary(result: StageResult | null | undefined): string {
  if (!result) return "";
  const stages = result.stage === "daily" ? (result.items as unknown as StageResult[]) : [result];
  const parts = stages.flatMap((stage) =>
    Object.entries(stage.counts)
      .filter(([, count]) => count)
      .map(([name, count]) => `${count} ${name.replace(/_/g, " ")}`),
  );
  if (stages.length > 1) return "The results are on Today.";
  return parts.join(", ") || result.messages[0] || "Nothing new.";
}

export default function App() {
  const [{ view, jobId }, go] = useRoute();
  const wide = useWide();
  useFocusKeeper();
  const [theme, setTheme] = useState(currentTheme);
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  const [today, setToday] = useState<TodayData | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const [running, setRunning] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const main = useRef<HTMLElement>(null);
  const nextToast = useRef(0);

  const notify = useCallback<Notify>((tone, message, detail, action) => {
    nextToast.current += 1;
    const toast = { id: nextToast.current, tone, message, detail, action };
    setToasts((current) => addToast(current, toast));
  }, []);
  const dismiss = useCallback(
    (id: number) => setToasts((current) => current.filter((toast) => toast.id !== id)),
    [],
  );

  const load = useCallback(async () => {
    try {
      const [day, totals] = await Promise.all([api.today(), api.stats()]);
      setToday(day);
      setStats(totals);
      setError("");
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, []);
  const changed = useCallback(() => setVersion((n) => n + 1), []);
  useEffect(() => {
    void load();
  }, [load, version]);

  // Follow a run to its end. Work can also start elsewhere, so this picks it up.
  const follow = useCallback(async (): Promise<StageResult | null> => {
    let silent = 0;
    for (;;) {
      await wait(2000);
      const status = await api.runStatus().catch(() => null);
      silent = status ? 0 : silent + 1;
      if (silent >= 15)
        throw new Error("JobSeeker stopped answering. Check that it is still running.");
      if (!status || status.status === "running") continue;
      if (status.status === "finished") return status.result ?? null;
      throw new Error(status.error || "JobSeeker was restarted before this was done.");
    }
  }, []);

  const run = useCallback(
    async (label: string, starts: (() => Promise<unknown>)[]) => {
      setRunning(label);
      notify("info", label, "You can keep using JobSeeker while it works.");
      let last: StageResult | null = null;
      try {
        for (const start of starts) {
          await start();
          last = await follow();
        }
        // Nothing to start means it was already under way when the page opened.
        if (!starts.length) last = await follow();
        notify("success", "Finished", summary(last));
      } catch (problem) {
        notify("error", "It could not finish", (problem as Error).message);
      } finally {
        setRunning(null);
        changed();
      }
    },
    [changed, follow, notify],
  );

  const runTask = (task: Task) =>
    void run(
      task.label,
      task.stages.map((stage) => () => api.run(stage, task.live ? { live: true } : {})),
    );
  const finish = (applicationId: number, company: string, notReceived: boolean) =>
    void run(`Opening the form for ${company}`, [
      () => api.formAction(applicationId, "finish", notReceived),
    ]);

  useEffect(() => {
    api.runStatus().then(
      (status) => {
        if (status.status === "running") void run("A run is under way", []);
      },
      () => undefined,
    );
    // Once, when the page opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(typed.trim()), 260);
    return () => window.clearTimeout(timer);
  }, [typed]);
  // Searching from any other screen looks through all the jobs.
  useEffect(() => {
    if (search && view !== "matches" && view !== "applications") go("matches");
    // Only a new search should move the page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  // A new screen starts at the top, with its heading read out.
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    window.scrollTo(0, 0);
    if (document.activeElement?.id !== "find")
      main.current?.querySelector("h1")?.focus({ preventScroll: true });
  }, [view]);

  const pilot = today?.autopilot;
  const setPilot = (next: Pilot) => {
    setToday((current) => current && { ...current, autopilot: next });
    changed();
  };
  async function pause() {
    if (!pilot) return;
    try {
      const next = await api.setAutopilot({ paused: !pilot.rules.paused });
      setPilot(next);
      notify("success", next.rules.paused ? "Paused. Nothing goes out." : "Autopilot is on");
    } catch (problem) {
      notify("error", "Could not change that", (problem as Error).message);
    }
  }

  const shared = { pilot, onChanged: changed, onFinish: finish, running: Boolean(running), notify };
  const openPanel = jobId !== null && !(view === "matches" && wide);

  const messages = <Toasts toasts={toasts} onDismiss={dismiss} />;

  return (
    <>
      <a
        className="skip"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          main.current?.querySelector("h1")?.focus();
        }}
      >
        Skip to content
      </a>
      <div className="app">
        <Sidebar
          view={view}
          pilot={pilot}
          onPause={() => void pause()}
          counts={{
            today: today ? waitingCount(today) : 0,
            matches: pilot?.matches.reduce((sum, band) => sum + band.count, 0),
            replies: today?.replies_total,
            answers: today?.questions.length,
          }}
        />
        <div>
          <TopBar
            search={typed}
            onSearch={setTyped}
            onAdd={() => setAdding(true)}
            onRun={runTask}
            running={running}
            pilot={pilot}
            theme={theme}
            onTheme={() => {
              const next = theme === "dark" ? "light" : "dark";
              applyTheme(next);
              setTheme(next);
            }}
          />
          <main id="main" ref={main}>
            {view === "matches" ? (
              <Matches
                {...shared}
                search={search}
                jobId={jobId}
                version={version}
                onOpen={(id) => go("matches", id)}
              />
            ) : view === "applications" ? (
              <Applications
                search={search}
                version={version}
                onOpen={(id) => go("applications", id)}
              />
            ) : view === "answers" ? (
              <Answers version={version} onChanged={changed} notify={notify} />
            ) : view === "credit" ? (
              <Credit version={version} onChanged={changed} notify={notify} />
            ) : view === "settings" ? (
              <Settings notify={notify} />
            ) : view === "replies" ? (
              <Replies
                version={version}
                live={Boolean(pilot?.email_live)}
                onChanged={changed}
                notify={notify}
              />
            ) : !today || !pilot ? (
              error ? (
                <LoadFailed detail={error} onRetry={() => void load()} />
              ) : (
                <Loading />
              )
            ) : view === "autopilot" ? (
              <Autopilot pilot={pilot} onSaved={setPilot} notify={notify} />
            ) : (
              <Today {...shared} data={today} stats={stats} />
            )}
          </main>
        </div>
      </div>
      <TabBar view={view} />

      {openPanel ? (
        <Panel key={jobId} onClose={() => go(view)}>
          <JobPanel {...shared} jobId={jobId} />
          {messages}
        </Panel>
      ) : null}
      {adding ? (
        <Panel onClose={() => setAdding(false)}>
          <AddJob
            notify={notify}
            onClose={() => setAdding(false)}
            onAdded={(id) => {
              setAdding(false);
              changed();
              go("matches", id);
            }}
          />
          {messages}
        </Panel>
      ) : null}
      {openPanel || adding ? null : messages}
    </>
  );
}
