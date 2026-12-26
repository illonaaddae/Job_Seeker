/** The small shared pieces: company mark, status tag, empty and loading states. */
import type { CSSProperties, ReactNode } from "react";
import { initials } from "../lib/format";
import { Icon } from "./Icons";

export type Notify = (
  tone: "info" | "success" | "error",
  message: string,
  detail?: string,
  action?: { label: string; run: () => void },
) => void;

export function Mark({ name }: { name: string }) {
  return (
    <span className="mark" aria-hidden="true">
      {initials(name)}
    </span>
  );
}

/** The dot colour repeats what the words say, it never replaces them. */
export function Tag({ dot, children }: { dot: string; children: ReactNode }) {
  return (
    <span className="tag" style={{ "--dot": `var(${dot})` } as CSSProperties}>
      {children}
    </span>
  );
}

export function PageHead({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <>
      <h1 tabIndex={-1}>{title}</h1>
      {children ? <p className="lead">{children}</p> : null}
    </>
  );
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div className="stack" role="status">
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="h-20 animate-pulse rounded-2xl bg-(--tint)" />
      ))}
    </div>
  );
}

/** Shown above what is already on screen, so nothing being typed is lost. */
export function Stale({ detail, onRetry }: { detail: string; onRetry: () => void }) {
  return (
    <div className="card head" role="alert">
      <p className="grow basis-72">
        <b className="block">This could not be refreshed, so it may be out of date</b>
        <span className="text-soft">{detail}</span>
      </p>
      <button type="button" className="btn" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}

/** Shown in place of a screen that could not load. */
export function LoadFailed({ detail, onRetry }: { detail: string; onRetry: () => void }) {
  return (
    <div className="card empty mt-6" role="alert">
      <h2>This page could not load</h2>
      <p className="mt-1 mb-4 text-soft">{detail}</p>
      <button type="button" className="btn" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}

export function Fold({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="border-t border-(--line)">
      <summary>
        {title}
        <Icon name="down" />
      </summary>
      <div className="pb-4">{children}</div>
    </details>
  );
}

export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="kv">
      {rows.map(([name, value], index) => (
        <div key={index}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
