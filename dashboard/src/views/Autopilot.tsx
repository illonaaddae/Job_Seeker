import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Facts, PageHead, type Notify } from "../components/Ui";
import { plural, when } from "../lib/format";
import { href } from "../lib/router";
import type { Autopilot as Pilot, AutopilotRules } from "../types";

function Command({ children }: { children: string }) {
  return (
    <code className="mt-2 block overflow-x-auto rounded-xl bg-(--tint) px-4 py-3 text-sm">
      {children}
    </code>
  );
}

export function Autopilot({
  pilot,
  onSaved,
  notify,
}: {
  pilot: Pilot;
  onSaved: (pilot: Pilot) => void;
  notify: Notify;
}) {
  const { limits, ai, schedule } = pilot;
  // A choice shows at once, and goes back if it could not be saved.
  const [pending, setPending] = useState<Partial<AutopilotRules>>({});
  const rules = { ...pilot.rules, ...pending };
  const alone = rules.auto_approve_score > 0;
  const [score, setScore] = useState(rules.auto_approve_score || 80);
  useEffect(() => {
    if (rules.auto_approve_score) setScore(rules.auto_approve_score);
  }, [rules.auto_approve_score]);

  async function save(changes: Partial<AutopilotRules>, message: string) {
    setPending((current) => ({ ...current, ...changes }));
    try {
      onSaved(await api.setAutopilot(changes));
      notify("success", message);
    } catch (error) {
      notify("error", "Could not save that", (error as Error).message);
      if (changes.auto_approve_score !== undefined)
        setScore(pilot.rules.auto_approve_score || 80);
    } finally {
      // Only what this save was about. Another one may still be on its way.
      setPending((current) => {
        const left = { ...current };
        for (const key of Object.keys(changes) as (keyof AutopilotRules)[])
          if (left[key] === changes[key]) delete left[key];
        return left;
      });
    }
  }

  // Saved a moment after the slider settles, however it was moved: dragging,
  // arrow keys, or a screen reader's swipe, which sends nothing but the change.
  const settle = useRef(0);
  function moveScore(next: number) {
    setScore(next);
    window.clearTimeout(settle.current);
    if (!alone) return;
    settle.current = window.setTimeout(
      () => void save({ auto_approve_score: next }, `Scores of ${next} or more go out alone`),
      600,
    );
  }

  const tallest = Math.max(1, ...pilot.matches.map((band) => band.count));
  const above = pilot.matches
    .filter((band) => band.score >= score)
    .reduce((total, band) => total + band.count, 0);
  const total = pilot.matches.reduce((sum, band) => sum + band.count, 0);
  const caps = [...new Set([3, 5, 8, 12, 20, limits.daily_max, rules.daily_limit])].sort(
    (a, b) => a - b,
  );

  return (
    <>
      <PageHead title="Autopilot">How much happens without you.</PageHead>
      <div className="stack">
        <section className="card head">
          <div className="grow basis-72">
            <h2>
              {rules.paused ? "It’s paused" : pilot.email_live ? "It’s on" : "It’s in practice mode"}
            </h2>
            <p className="text-soft">
              {rules.paused
                ? "Nothing is sent until you turn it back on."
                : pilot.email_live
                  ? `${plural(pilot.sent_today, "application")} sent today, of ${rules.daily_limit} at most.`
                  : "It finds jobs and writes applications, but sends nothing."}
            </p>
          </div>
          <button
            type="button"
            className="btn"
            onClick={() =>
              void save(
                { paused: !rules.paused },
                rules.paused ? "Autopilot is on" : "Paused. Nothing goes out.",
              )
            }
          >
            {rules.paused ? "Turn it back on" : "Pause"}
          </button>
        </section>

        {!pilot.email_live ? (
          <section className="card">
            <h2>Going live</h2>
            <p className="mt-1 max-w-[70ch]">
              There is one master switch, and it is kept out of this page on purpose. When you are
              happy with what you see, open the <b>.env</b> file in the JobSeeker folder, set this
              line, and start JobSeeker again.
            </p>
            <Command>SEND_ENABLED=true</Command>
          </section>
        ) : null}

        <section className="card">
          <fieldset>
            <legend>
              <h2>Who says yes to each application?</h2>
            </legend>
            <div className="choices">
              <label>
                <input
                  type="radio"
                  name="mode"
                  checked={alone}
                  onChange={() =>
                    void save({ auto_approve_score: score }, `Scores of ${score} or more go out alone`)
                  }
                />
                <span>
                  <b className="block">Apply for me</b>
                  <small>Strong matches go out without asking. It stops only when it is stuck.</small>
                </span>
              </label>
              <label>
                <input
                  type="radio"
                  name="mode"
                  checked={!alone}
                  onChange={() => {
                    window.clearTimeout(settle.current);
                    void save({ auto_approve_score: 0 }, "Every application waits for your yes");
                  }}
                />
                <span>
                  <b className="block">Ask me first</b>
                  <small>Everything is written and ready. Each one waits for your yes.</small>
                </span>
              </label>
            </div>
          </fieldset>
          <label className="chk mt-4">
            <input
              type="checkbox"
              checked={rules.apply_online}
              onChange={(event) =>
                void save(
                  { apply_online: event.target.checked },
                  event.target.checked
                    ? "It may fill in and submit company forms"
                    : "Company forms are left to you",
                )
              }
            />
            <span>
              <b className="block">Fill in and submit company forms</b>
              <small>
                On Greenhouse, Lever and Ashby pages, using Chrome on this computer. Without it,
                only email applications go out.
              </small>
            </span>
          </label>
          <label className="chk">
            <input
              type="checkbox"
              checked={rules.accept_privacy}
              onChange={(event) =>
                void save(
                  { accept_privacy: event.target.checked },
                  event.target.checked
                    ? "It may tick required privacy notices"
                    : "Privacy notices will wait for you",
                )
              }
            />
            <span>
              <b className="block">Tick required privacy notices for me</b>
              <small>
                Only the “I have read how you use my data” box. Never marketing, and never a promise
                in your name.
              </small>
            </span>
          </label>
        </section>

        <div className="two">
          <section className="card">
            <h2>
              <label htmlFor="score">Apply alone from a score of {score}</label>
            </h2>
            <p className="text-soft" id="score-note">
              {alone ? "" : "Used when “Apply for me” is chosen. "}
              {total
                ? `${above} of your ${plural(total, "undecided match", "undecided matches")} would go out alone.`
                : "No undecided matches to compare with yet."}
            </p>
            {total ? (
              <div className="hist" aria-hidden="true">
                {pilot.matches.map((band) => (
                  <div key={band.score} className={band.score >= score ? "on" : ""}>
                    {band.count}
                    <i style={{ height: (band.count / tallest) * 100 }} />
                    {band.score}
                  </div>
                ))}
              </div>
            ) : null}
            <input
              id="score"
              type="range"
              min={limits.score_min}
              max={95}
              step={5}
              value={score}
              aria-describedby="score-note"
              onChange={(event) => moveScore(Number(event.target.value))}
            />
            <label className="lab" htmlFor="cap">
              Most applications in a day
            </label>
            <select
              id="cap"
              className="field max-w-40"
              value={rules.daily_limit}
              onChange={(event) =>
                void save(
                  { daily_limit: Number(event.target.value) },
                  `At most ${event.target.value} a day`,
                )
              }
            >
              {caps.map((cap) => (
                <option key={cap}>{cap}</option>
              ))}
            </select>
          </section>
          <section className="card">
            <h2>What it will never do</h2>
            <ul className="mt-3 grid list-disc gap-2 pl-5">
              <li>Guess an answer. A new question comes to you.</li>
              <li>Press submit twice on the same form.</li>
              <li>Get around an “I’m not a robot” check. It hands that to you.</li>
              <li>Apply where the company asks for no AI or automation.</li>
              <li>Apply to the same company twice in {pilot.cooldown_days} days.</li>
              <li>Answer an email about pay, dates or an offer.</li>
            </ul>
            <a className="link mt-2" href={href("answers")}>
              Your answers
            </a>
          </section>
        </div>

        <section className="card">
          <h2>Behind the scenes</h2>
          <Facts
            rows={[
              [
                "Daily run",
                schedule.installed ? (
                  `${schedule.weekends ? "Every day" : "Weekdays"} at ${schedule.at || "the set time"}, while this computer is on`
                ) : (
                  <>
                    Not set up. It only runs when you press Run.
                    {schedule.supported ? (
                      <>
                        {" "}
                        To run it every weekday morning, type this in the JobSeeker folder:
                        <Command>python3 -m jobseeker schedule install</Command>
                      </>
                    ) : null}
                  </>
                ),
              ],
              ["Last run", pilot.last_run ? when(pilot.last_run.at) : "Never"],
              [
                "Company forms",
                pilot.blocked_by
                  ? `Not submitting right now: ${pilot.blocked_by}.`
                  : "Ready to fill in and submit",
              ],
              [
                "Writer",
                <>
                  {ai.service
                    ? `${ai.model}, ${ai.used} of ${ai.limit} calls used today. `
                    : "Free templates. AI writing is not running. "}
                  <a className="link" href={href("credit")}>
                    AI credit
                  </a>
                </>,
              ],
            ]}
          />
        </section>
      </div>
    </>
  );
}
