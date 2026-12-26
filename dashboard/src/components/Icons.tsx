/** Drawn here so the set matches the product and no icon package ships. */
const PATHS = {
  today: "M4 11 12 4l8 7v9h-5v-6H9v6H4Z",
  matches: "M11 4a7 7 0 1 1 0 14 7 7 0 0 1 0-14Zm5 12 4 4",
  applications: "M4 5h16v14H4ZM4 10h16M9 10v9",
  replies: "M4 6h16v12H4Zm0 1 8 6 8-6",
  answers: "M5 4h14v16H5ZM9 9h6M9 13h6",
  autopilot: "M4 8h10M18 8h2M4 16h2M10 16h10M14 8a2 2 0 1 0 4 0 2 2 0 0 0-4 0ZM6 16a2 2 0 1 0 4 0 2 2 0 0 0-4 0Z",
  credit: "M4 6.5h16v11H4ZM4 10h16M7 14.5h4",
  settings: "M12 4a4 4 0 1 1 0 8 4 4 0 0 1 0-8ZM4.5 20c.8-3.6 3.8-5 7.5-5s6.7 1.4 7.5 5",
  sun: "M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8ZM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4",
  moon: "M20 14.5A8.5 8.5 0 1 1 9.5 4 7 7 0 0 0 20 14.5Z",
  close: "M6 6l12 12M18 6 6 18",
  plus: "M12 5v14M5 12h14",
  check: "M5 12.5 10 17.5 19 7",
  down: "M6 9.5l6 6 6-6",
  run: "M20 5v5h-5M4 19v-5h5M19 10a7.5 7.5 0 0 0-13.5-2M5 14a7.5 7.5 0 0 0 13.5 2",
  link: "M14 5h5v5M19 5l-8 8M10 6H5v13h13v-5",
  file: "M6 3.5h8l4 4V20.5H6ZM14 3.5v4h4M12 11v5M9.5 14l2.5 2.5 2.5-2.5",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12ZM12 9a3 3 0 1 1 0 6 3 3 0 0 1 0-6Z",
  hidden: "M3.5 3.5l17 17M9.9 5.8A9.5 9.5 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a17 17 0 0 1-3.2 3.9M6.3 7.9A17 17 0 0 0 2.5 12S6 18.5 12 18.5c1 0 1.9-.2 2.7-.5",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="shrink-0"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

export function Logo() {
  return (
    <svg width="36" height="36" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <rect width="36" height="36" rx="11" fill="var(--deep)" />
      <path
        d="M10 23.5 15 18.5l3.5 2.5 5-7M19.5 13.5h5v5"
        stroke="var(--spark)"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
