function parse(value: string | null | undefined): Date | null {
  if (!value) return null;
  const zoned = /Z$|[+-]\d\d:?\d\d$/.test(value);
  const date = new Date(value.length <= 10 ? `${value}T00:00:00` : zoned ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** "Today, 06:14", "Yesterday", "Tue", or "3 Nov". */
export function when(value: string | null | undefined): string {
  const date = parse(value);
  if (!date) return "";
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const days = Math.ceil((start.getTime() - date.getTime()) / 86_400_000);
  if (days === 0)
    return `Today, ${date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
  if (days === 1) return "Yesterday";
  if (days > 1 && days < 7) return date.toLocaleDateString("en-GB", { weekday: "long" });
  const thisYear = date.getFullYear() === start.getFullYear();
  return date.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: thisYear ? undefined : "numeric",
  });
}

/** "Accra, Ghana", or "Remote" with the place when it adds something. */
export function place(job: { location: string; remote?: number }): string {
  const location = (job.location ?? "").trim();
  if (!job.remote) return location;
  if (!location) return "Remote";
  return /remote|anywhere|home based/i.test(location) ? location : `Remote, ${location}`;
}

/** The engine writes short lower case notes. This makes them sentences. */
export function sentences(...notes: string[]): string {
  return notes
    .map((note) => note.trim().replace(/\.$/, ""))
    .filter(Boolean)
    .map((note) => `${note[0].toUpperCase()}${note.slice(1)}.`)
    .join(" ");
}

export function initials(value: string): string {
  const words = value.trim().split(/[\s&]+/).filter(Boolean);
  if (!words.length) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}
