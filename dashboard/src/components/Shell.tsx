/** Everything around the screens: side navigation, phone tabs and the top bar. */
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { when } from "../lib/format";
import { href, type View } from "../lib/router";
import type { Theme } from "../lib/theme";
import type { Autopilot } from "../types";
import { Icon, Logo } from "./Icons";
import type { Notify } from "./Ui";

export type Counts = Partial<Record<View, number>>;

const NAV: { view: View; label: string; group?: string }[] = [
  { view: "today", label: "Today" },
  { view: "matches", label: "Matches" },
  { view: "applications", label: "Applications" },
  { view: "replies", label: "Replies" },
  { view: "answers", label: "Your answers", group: "Set up" },
  { view: "autopilot", label: "Autopilot" },
  { view: "credit", label: "AI credit" },
  { view: "settings", label: "Profile and settings" },
];

function pilotState(pilot: Autopilot): [string, string] {
  if (pilot.rules.paused) return ["Autopilot is paused", "Nothing will be sent"];
  if (!pilot.email_live) return ["Practice mode", "Everything runs, nothing is sent"];
  const last = pilot.last_run ? `Last ran ${when(pilot.last_run.at).toLowerCase()}` : "Not run yet";
  return ["Autopilot is on", last];
}

export function Sidebar({
  view,
  counts,
  pilot,
  onPause,
}: {
  view: View;
  counts: Counts;
  pilot: Autopilot | undefined;
  onPause: () => void;
}) {
  const [title, detail] = pilot ? pilotState(pilot) : ["", ""];
  return (
    <aside className="side">
      <p className="logo">
        <Logo />
        JobSeeker
      </p>
      <nav className="nav" aria-label="Main">
        {NAV.map((item) => (
          <div key={item.view}>
            {item.group ? <p className="nav-group">{item.group}</p> : null}
            <a href={href(item.view)} aria-current={view === item.view ? "page" : undefined}>
              <Icon name={item.view} />
              {item.label}
              {counts[item.view] ? <span className="count">{counts[item.view]}</span> : null}
            </a>
          </div>
        ))}
      </nav>
      {pilot ? (
        <div className="pilot">
          <b>{title}</b>
          <small>{detail}</small>
          <button type="button" className="btn w-full" onClick={onPause}>
            {pilot.rules.paused ? "Turn it back on" : "Pause"}
          </button>
        </div>
      ) : null}
    </aside>
  );
}

const TABS: { view: View; label: string }[] = [
  { view: "today", label: "Today" },
  { view: "matches", label: "Matches" },
  { view: "applications", label: "Applied" },
  { view: "replies", label: "Replies" },
  { view: "autopilot", label: "Autopilot" },
];

export function TabBar({ view }: { view: View }) {
  return (
    <nav className="tabbar" aria-label="Main, phone">
      {TABS.map((item) => (
        <a
          key={item.view}
          href={href(item.view)}
          aria-current={view === item.view ? "page" : undefined}
        >
          <Icon name={item.view} />
          {item.label}
        </a>
      ))}
    </nav>
  );
}

/** Each entry runs its stages in order. `live` ones may really send things. */
export interface Task {
  label: string;
  hint: string;
  stages: string[];
  live?: boolean;
}

const TASKS: Task[] = [
  { label: "Find new jobs", hint: "Reads every job board and scores what it finds", stages: ["discover", "score"] },
  { label: "Write applications", hint: "Letters and a tailored CV for your best matches", stages: ["draft"] },
  { label: "Check for replies", hint: "Reads your inbox and prepares answers", stages: ["replies", "respond"] },
  { label: "Find company emails", hint: "Addresses that companies publish themselves", stages: ["prospect_local"] },
];

export function TopBar({
  search,
  onSearch,
  onAdd,
  onRun,
  running,
  pilot,
  theme,
  onTheme,
}: {
  search: string;
  onSearch: (value: string) => void;
  onAdd: () => void;
  onRun: (task: Task) => void;
  running: string | null;
  pilot: Autopilot | undefined;
  theme: Theme;
  onTheme: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    const onPointer = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onPointer);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  const live = Boolean(pilot?.email_live && !pilot.rules.paused);
  const everything: Task = {
    label: live ? "Run everything now" : "Do a practice run",
    hint: live
      ? "The full daily run. It applies and sends by your Autopilot rules"
      : "The full daily run, but nothing is sent",
    stages: ["daily"],
    live,
  };

  return (
    <header className="top">
      <form role="search" onSubmit={(event) => event.preventDefault()}>
        <label className="sr-only" htmlFor="find">
          Search roles and companies
        </label>
        <input
          id="find"
          type="search"
          className="field"
          placeholder="Find a role or company"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
        />
      </form>
      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        <button type="button" className="btn max-sm:hidden" onClick={onAdd}>
          Add a job link
        </button>
        <div
          className="relative"
          ref={box}
          onBlur={(event) => {
            if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget))
              setOpen(false);
          }}
        >
          <button
            ref={button}
            type="button"
            className="btn btn-main"
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
          >
            {running ? "Working" : "Run"}
            <Icon name="down" size={16} />
          </button>
          {open ? (
            <div className="menu">
              {running ? (
                <p className="px-3 py-2 text-sm text-soft">
                  {running}. You can start something else when it is done.
                </p>
              ) : null}
              {[everything, ...TASKS].map((task) => (
                <button
                  key={task.label}
                  type="button"
                  disabled={Boolean(running)}
                  onClick={() => {
                    setOpen(false);
                    // This item is about to go, so focus moves first.
                    button.current?.focus();
                    onRun(task);
                  }}
                >
                  <b className="block">{task.label}</b>
                  <small>{task.hint}</small>
                </button>
              ))}
              <button
                type="button"
                className="sm:hidden"
                onClick={() => {
                  setOpen(false);
                  button.current?.focus();
                  onAdd();
                }}
              >
                <b className="block">Add a job link</b>
                <small>For a role you found yourself</small>
              </button>
            </div>
          ) : null}
        </div>
        <button
          type="button"
          className="btn-icon"
          onClick={onTheme}
          aria-label={theme === "dark" ? "Switch to light" : "Switch to dark"}
        >
          <Icon name={theme === "dark" ? "sun" : "moon"} />
        </button>
        <a className="btn-icon min-[861px]:hidden" href={href("settings")} aria-label="Profile and settings">
          <Icon name="settings" />
        </a>
      </div>
    </header>
  );
}

/** Adding a role the user found themselves. */
export function AddJob({
  onAdded,
  onClose,
  notify,
}: {
  onAdded: (jobId: number) => void;
  onClose: () => void;
  notify: Notify;
}) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { job } = await api.importUrl(url.trim());
      notify("success", "Added", `${job.title} at ${job.company_name}`);
      onAdded(job.id);
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit}>
      <h2 id="panel-title">Add a job you found</h2>
      <label className="lab" htmlFor="job-url">
        Link to the job
      </label>
      <input
        id="job-url"
        type="url"
        required
        className="field"
        placeholder="https://"
        value={url}
        onChange={(event) => setUrl(event.target.value)}
        aria-describedby={error ? "job-url-error" : undefined}
        aria-invalid={error ? true : undefined}
      />
      {error ? (
        <p id="job-url-error" role="alert" className="mt-2 font-semibold text-bad">
          {error}
        </p>
      ) : null}
      <div className="acts mt-5">
        <button type="submit" className="btn btn-main" disabled={busy || !url.trim()}>
          {busy ? "Reading it" : "Read and score it"}
        </button>
        <button type="button" className="btn" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}
