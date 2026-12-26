/** What a stored status means to the person reading it. */
import type { Application, Autopilot } from "../types";

export interface Stage {
  label: string;
  dot: string;
  /** What happens next, in a sentence. */
  next: string;
}

const FORM: Record<string, Stage> = {
  questions: {
    label: "Has a question",
    dot: "--warm",
    next: "Their form asks something you have not answered yet. Answer it and it is ready.",
  },
  needs_you: {
    label: "Needs you",
    dot: "--warm",
    next: "The form is waiting for you to finish it.",
  },
  unclear: {
    label: "Check this one",
    dot: "--bad",
    next: "It may have reached them, but nothing confirmed it. Look for it in your email before trying again.",
  },
  submitting: { label: "Being sent", dot: "--wait", next: "It is going out right now." },
};

const STATUS: Record<string, Stage> = {
  draft: { label: "Waiting for your yes", dot: "--wait", next: "Read it, then approve it to go out." },
  approved: { label: "Approved", dot: "--wait", next: "" },
  sent: { label: "Applied", dot: "--field", next: "Now we wait. Your inbox is checked for their reply." },
  failed: { label: "Did not send", dot: "--bad", next: "Approve it again to retry." },
  replied: { label: "Replied", dot: "--ok", next: "They wrote back. Follow ups have stopped." },
  interview: { label: "Interview", dot: "--ok", next: "They want to talk. Follow ups have stopped." },
  offer: { label: "Offer", dot: "--ok", next: "Congratulations. This one is yours to answer." },
  rejected: { label: "Closed", dot: "--bad", next: "They chose someone else. Nothing more to do." },
  ghosted: { label: "No answer", dot: "--field", next: "They never replied. Nothing more to do." },
  withdrawn: { label: "Skipped", dot: "--field", next: "You are not applying to this one." },
};

/** When an approved application really goes out, given how Autopilot is set. */
export function goesOut(pilot: Autopilot | undefined, channel: Application["channel"]): string {
  if (!pilot) return "";
  if (channel === "portal" && !pilot.rules.apply_online)
    return "It stays here, because filling in company forms is switched off on Autopilot.";
  if (!pilot.email_live) return "Practice mode is on, so it stays here until you go live.";
  if (pilot.rules.paused) return "Autopilot is paused, so it stays here until you turn it back on.";
  return "It goes out on the next run.";
}

export function stageOf(
  application: Pick<Application, "status" | "form_state"> & { form_note?: string },
): Stage {
  if (application.status === "withdrawn" && /taken (this job )?down/.test(application.form_note ?? ""))
    return { label: "Job closed", dot: "--bad", next: "The company has taken this job down." };
  if (application.status === "approved" && FORM[application.form_state])
    return FORM[application.form_state];
  return STATUS[application.status];
}

export const STATUS_LABEL = (status: string) => STATUS[status]?.label ?? status;

export const REPLY_KIND: Record<string, { label: string; dot: string }> = {
  interested: { label: "Interested", dot: "--ok" },
  offer: { label: "Offer", dot: "--ok" },
  rejection: { label: "Closed", dot: "--bad" },
  bounce: { label: "Did not arrive", dot: "--bad" },
  auto_ack: { label: "Automatic reply", dot: "--field" },
};
