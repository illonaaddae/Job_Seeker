import { useEffect, useState } from "react";
import { api, getToken, setToken } from "../api";
import { PasswordField } from "../components/PasswordField";
import { Facts, Loading, LoadFailed, PageHead, Tag, type Notify } from "../components/Ui";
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

const LINKS: [string, string][] = [
  ["Name", "full_name"],
  ["Headline", "headline"],
  ["Email", "email"],
  ["Phone", "phone"],
  ["Location", "location"],
  ["Available", "availability"],
  ["Website", "website"],
  ["LinkedIn", "linkedin"],
  ["GitHub", "github"],
];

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
  const list = (key: string) => ((profile?.targeting[key] as string[] | undefined) ?? []).join(", ");

  return (
    <>
      <PageHead title="Profile and settings">
        What every application says about you, and what is connected.
      </PageHead>
      {!profile || !session ? (
        <Loading />
      ) : (
        <div className="stack">
          <div className="two">
            <section className="card">
              <h2>About you</h2>
              <Facts
                rows={LINKS.filter(([, key]) => profile.identity[key]).map(([label, key]) => [
                  label,
                  profile.identity[key],
                ])}
              />
              <p className="mt-3 text-sm text-soft">
                Read from your profile file in the data folder. Change it there and start JobSeeker
                again.
              </p>
            </section>
            <section className="card">
              <h2>What is connected</h2>
              <ul className="rows">
                {(profile.readiness ?? []).map((check) => (
                  <li key={check.key}>
                    <span className="grow">
                      <Tag dot={check.ready ? "--ok" : "--field"}>{check.label}</Tag>
                      <small className="block">{check.ready ? "Ready" : check.how}</small>
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </div>
          <section className="card">
            <h2>What counts as a match</h2>
            <Facts
              rows={(
                [
                  ["Jobs you want", list("roles")],
                  ["Never show", list("exclude_keywords")],
                  ["Your main skills", profile.skills.core.join(", ")],
                  ["Also useful", profile.skills.secondary.join(", ")],
                ] as [string, string][]
              ).filter(([, value]) => value)}
            />
          </section>
          <Password session={session} onChanged={load} notify={notify} />
          <ApiToken notify={notify} />
          {session.auth_required ? (
            <button
              type="button"
              className="btn justify-self-start"
              onClick={() => void api.signOut()}
            >
              Sign out
            </button>
          ) : null}
        </div>
      )}
    </>
  );
}
