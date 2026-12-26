import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Icon } from "../components/Icons";
import { Facts, Loading, LoadFailed, PageHead, Stale, type Notify } from "../components/Ui";
import { plural } from "../lib/format";
import type { Credit as Data } from "../types";

const ACCOUNTS = {
  openai: {
    name: "OpenAI",
    billing: "https://platform.openai.com/settings/organization/billing/overview",
  },
  claude: { name: "Claude", billing: "https://platform.claude.com/settings/billing" },
};

function account(data: Data) {
  return ACCOUNTS[data.service === "claude" ? "claude" : "openai"];
}

/** Cents matter here, and so do parts of one while little has been spent. */
function dollars(amount: number): string {
  if (amount > 0 && amount < 0.01) return "under $0.01";
  return `$${amount.toFixed(2)}`;
}

function status(data: Data): [string, string] {
  if (!data.on)
    return ["AI writing is off", "Nothing is spent. Letters use free templates until you turn it on."];
  if (data.blocked)
    return ["AI writing is blocked", "AI_ENABLED is false in the .env file, so nothing is spent."];
  if (data.left <= data.keep)
    return [
      "AI writing has stopped",
      `Your credit is down to the ${dollars(data.keep)} you keep. Letters use free templates until you top up.`,
    ];
  if (!data.priced)
    return [
      "AI writing is not working",
      `The price of ${data.model} is not known, so it is not used. Choose another model in the .env file.`,
    ];
  if (!data.working)
    return [
      "AI writing is not working",
      "The key is missing or was refused. Letters use free templates, and it tries again later.",
    ];
  return ["AI writing is on", `It stops by itself when ${dollars(data.keep)} is left.`];
}

function CreditForm({ data, onSave }: { data: Data; onSave: (left: number, keep: number) => Promise<boolean> }) {
  // Empty until typed in, so the count going down never overwrites it.
  const [left, setLeft] = useState("");
  const [keep, setKeep] = useState(String(data.keep));
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="mt-4"
      onSubmit={async (event) => {
        event.preventDefault();
        setBusy(true);
        if (await onSave(Number(left), Number(keep))) setLeft("");
        setBusy(false);
      }}
    >
      <div className="flex flex-wrap gap-x-5">
        <div className="grow basis-52">
          <label className="lab" htmlFor="left">
            Credit on your account now, in dollars
          </label>
          <input
            id="left"
            type="number"
            inputMode="decimal"
            min="0"
            max="1000"
            step="0.01"
            required
            className="field"
            value={left}
            aria-describedby="left-note"
            onChange={(event) => setLeft(event.target.value)}
          />
        </div>
        <div className="grow basis-52">
          <label className="lab" htmlFor="keep">
            Always keep at least, in dollars
          </label>
          <input
            id="keep"
            type="number"
            inputMode="decimal"
            min="0"
            max="1000"
            step="0.01"
            required
            className="field"
            value={keep}
            onChange={(event) => setKeep(event.target.value)}
          />
        </div>
      </div>
      <p id="left-note" className="mt-2 text-sm text-soft">
        Copy the figure from the {account(data).name} billing page after each top up. Saving it does
        not turn AI writing on.
      </p>
      <div className="acts mt-4">
        <button type="submit" className="btn btn-main" disabled={busy || !left || !keep}>
          Save
        </button>
        <a className="btn" href={account(data).billing} target="_blank" rel="noreferrer">
          Top up at {account(data).name}
          <Icon name="link" size={18} />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      </div>
    </form>
  );
}

export function Credit({
  version,
  onChanged,
  notify,
}: {
  version: number;
  onChanged: () => void;
  notify: Notify;
}) {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () =>
      api.credit().then(
        (payload) => {
          setData(payload);
          setError("");
        },
        (problem: Error) => setError(problem.message),
      ),
    [],
  );
  useEffect(() => {
    void load();
  }, [load, version]);

  async function save(changes: Parameters<typeof api.setCredit>[0], message: string) {
    setBusy(true);
    try {
      setData(await api.setCredit(changes));
      notify("success", message);
      onChanged();
      return true;
    } catch (problem) {
      notify("error", "Could not save that", (problem as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!data)
    return (
      <>
        <PageHead title="AI credit" />
        <div className="stack">
          {error ? <LoadFailed detail={error} onRetry={() => void load()} /> : <Loading />}
        </div>
      </>
    );

  const [title, detail] = status(data);
  // What stands between the person and the button, in the order to fix it.
  const missing = !data.service
    ? "There is no OpenAI key yet."
    : !data.priced
      ? `The price of ${data.model} is not known, so it cannot be kept to a limit. Choose another model in the .env file.`
    : data.left <= data.keep
      ? "Enter your credit below first. It has to be more than the amount you keep."
      : "";

  return (
    <>
      <PageHead title="AI credit">
        What writing with AI costs, and when it stops. Everything else in JobSeeker is free.
      </PageHead>
      <div className="stack">
        {error ? <Stale detail={error} onRetry={() => void load()} /> : null}
        <section className="card head">
          <div className="grow basis-72">
            <h2>{title}</h2>
            <p className="text-soft">{detail}</p>
            {!data.on && missing ? (
              <p id="missing" className="mt-1 font-semibold">
                {missing}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            className={data.on ? "btn" : "btn btn-main"}
            disabled={busy || (!data.on && Boolean(missing))}
            aria-describedby={!data.on && missing ? "missing" : undefined}
            onClick={() =>
              void save({ on: !data.on }, data.on ? "AI writing is off" : "AI writing is on")
            }
          >
            {data.on ? "Turn it off" : "Turn it on"}
          </button>
        </section>

        <div className="two">
          <section className="card">
            <h2>Credit left</h2>
            <p className="mt-2 text-[40px] leading-tight font-bold tabular-nums">
              {dollars(data.left)}
            </p>
            <p className="text-soft">
              {data.applications_left
                ? `Enough for about ${plural(data.applications_left, "more application")}, keeping ${dollars(data.keep)}.`
                : "Not enough to write with yet."}
            </p>
            <CreditForm
              data={data}
              onSave={(left, keep) => save({ left, keep }, "Credit saved")}
            />
          </section>
          <section className="card">
            <h2>Spent by JobSeeker</h2>
            <Facts
              rows={[
                ["Today", dollars(data.spent_today)],
                ["This month", dollars(data.spent_month)],
                [
                  "Each application",
                  data.counted
                    ? `About ${dollars(data.per_application)}`
                    : `About ${dollars(data.per_application)}, a guess until five are written`,
                ],
                ["AI calls today", `${data.calls_today} of ${data.calls_limit} at most`],
                ...(data.model ? ([["Writer", data.model]] as [string, string][]) : []),
              ]}
            />
            <p className="mt-3 text-sm text-soft">
              This is JobSeeker’s own count, rounded up. It cannot see your {account(data).name}{" "}
              balance or what your other apps spend, so save the real figure now and then.
            </p>
          </section>
        </div>
      </div>
    </>
  );
}
