import { useEffect, useState } from "react";
import { api, getToken, setToken } from "../api";
import { Icon } from "../components/Icons";
import { PasswordField } from "../components/PasswordField";
import { Loading, LoadFailed, Mark, PageHead, Tag, type Notify } from "../components/Ui";
import type { Profile, SessionState } from "../types";

function Password({
  session,
  onChanged,
  notify,
}: {
  session: SessionState;
  onChanged: () => void;
  notify: Notify;
}) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (next.length < 10) return setError("Use at least 10 characters.");
    if (next !== again) return setError("The two new passwords are not the same.");
    setError("");
    setBusy(true);
    try {
      await api.changePassword(current, next);
      setCurrent("");
      setNext("");
      setAgain("");
      notify("success", "Password saved", "Every other device was signed out.");
      onChanged();
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Password</h2>
      <p className="text-soft">
        {session.password_set
          ? "Changing it signs out every other device."
          : "None is set. Anyone who can reach this page can use it, so set one before sharing it on a network."}
      </p>
      <form onSubmit={submit} className="max-w-md">
        {session.password_set ? (
          <PasswordField label="Current password" value={current} onChange={setCurrent} />
        ) : null}
        <PasswordField
          label="New password"
          value={next}
          onChange={setNext}
          autoComplete="new-password"
        />
        <PasswordField
          label="New password again"
          value={again}
          onChange={setAgain}
          autoComplete="new-password"
        />
        {error ? (
          <p role="alert" className="mt-3 font-semibold text-bad">
            {error}
          </p>
        ) : null}
        <button type="submit" className="btn btn-main mt-4" disabled={busy || !next}>
          {session.password_set ? "Change password" : "Set password"}
        </button>
      </form>
    </section>
  );
}

function ApiToken({ notify }: { notify: Notify }) {
  const [token, setValue] = useState(getToken());
  return (
    <section className="card">
      <h2>Access from another computer</h2>
      <p className="text-soft">
        Only needed when JobSeeker runs somewhere else. Kept in this browser only.
      </p>
      <form
        className="max-w-md"
        onSubmit={(event) => {
          event.preventDefault();
          setToken(token);
          notify("success", token ? "Access token saved" : "Access token removed");
        }}
      >
        <PasswordField label="Access token" value={token} onChange={setValue} autoComplete="off" />
        <button type="submit" className="btn mt-4">
          Save token
        </button>
      </form>
    </section>
  );
}

const FACTS: [string, string][] = [
  ["Email", "email"],
  ["Phone", "phone"],
  ["Location", "location"],
  ["Website", "website"],
  ["LinkedIn", "linkedin"],
  ["GitHub", "github"],
  ["Available", "availability"],
];

/** A web address without the parts nobody reads, and only a link when it is one. */
function Fact({ value }: { value: string }) {
  if (!/^https?:\/\//.test(value)) return value;
  return (
    <a className="link" href={value} target="_blank" rel="noreferrer">
      {value.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")}
      <Icon name="link" size={16} />
      <span className="sr-only">(opens in a new tab)</span>
    </a>
  );
}

function Words({ title, words }: { title: string; words: string[] }) {
  if (!words.length) return null;
  return (
    <div className="mt-5">
      <h3 className="text-[16px]">{title}</h3>
      <ul className="words">
        {words.map((word) => (
          <li key={word}>{word}</li>
        ))}
      </ul>
    </div>
  );
}

export function Settings({ notify }: { notify: Notify }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [session, setSession] = useState<SessionState | null>(null);
  const [error, setError] = useState("");

  function load() {
    Promise.all([api.profile(), api.session()]).then(
      ([loaded, state]) => {
        setProfile(loaded);
        setSession(state);
        setError("");
      },
      (problem: Error) => setError(problem.message),
    );
  }
  useEffect(load, []);

  if (error) return <LoadFailed detail={error} onRetry={load} />;
  const words = (key: string) => (profile?.targeting[key] as string[] | undefined) ?? [];
  const checks = profile?.readiness ?? [];
  const ready = checks.filter((check) => check.ready).length;

  return (
    <>
      <PageHead title="Profile and settings">
        What every application says about you, and what is connected.
      </PageHead>
      {!profile || !session ? (
        <Loading />
      ) : (
        <div className="stack">
          <section className="card">
            <div className="who">
              <Mark name={profile.identity.full_name ?? ""} />
              <div className="grow">
                <h2>{profile.identity.full_name}</h2>
                <p className="text-soft">{profile.identity.headline}</p>
              </div>
            </div>
            <dl className="facts">
              {FACTS.filter(([, key]) => profile.identity[key]).map(([label, key]) => (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>
                    <Fact value={profile.identity[key]} />
                  </dd>
                </div>
              ))}
            </dl>
            <p className="mt-5 text-sm text-soft">
              Read from your profile file in the data folder. Change it there and start JobSeeker
              again.
            </p>
          </section>
          <div className="pair">
            <section className="card">
              <h2>What counts as a match</h2>
              <Words title="Jobs you want" words={words("roles")} />
              <Words title="Your main skills" words={profile.skills.core} />
              <Words title="Also useful" words={profile.skills.secondary} />
              <Words title="Never show" words={words("exclude_keywords")} />
            </section>
            <section className="card">
              <h2>What is connected</h2>
              <p className="text-soft">
                {ready} of {checks.length} ready
              </p>
              <ul className="rows mt-2">
                {checks.map((check) => (
                  <li key={check.key} className="flex-wrap">
                    <b className="grow basis-48">{check.label}</b>
                    <Tag dot={check.ready ? "--ok" : "--field"}>
                      {check.ready ? "Ready" : "Not set up"}
                    </Tag>
                    {check.ready ? null : <small className="basis-full">{check.how}</small>}
                  </li>
                ))}
              </ul>
            </section>
          </div>
          <div className="pair">
            <Password session={session} onChanged={load} notify={notify} />
            <ApiToken notify={notify} />
          </div>
          {session.auth_required ? (
            <section className="card head">
              <div className="grow basis-60">
                <h2>Signed in on this browser</h2>
                <p className="text-soft">Sign out if other people use this computer.</p>
              </div>
              <button type="button" className="btn" onClick={() => void api.signOut()}>
                Sign out
              </button>
            </section>
          ) : null}
        </div>
      )}
    </>
  );
}
