/** Page controls for a long list, with the rows per page the user prefers. */
import { useCallback, useState } from "react";
import { Select } from "./Select";

const SIZES = [10, 25, 50, 100];
const KEY = "jobseeker.rows";

function savedSize(): number {
  try {
    const size = Number(localStorage.getItem(KEY));
    return SIZES.includes(size) ? size : 10;
  } catch {
    return 10;
  }
}

/** Page and size together, because changing the size starts again at page one. */
export function usePages() {
  const [size, setSize] = useState(savedSize);
  const [page, setPage] = useState(0);
  const resize = useCallback((next: number) => {
    setSize(next);
    setPage(0);
    try {
      localStorage.setItem(KEY, String(next));
    } catch {
      /* the choice just lasts until the page closes */
    }
  }, []);
  return { size, page, setPage, resize };
}

/** The first and last page, and the ones around this one. A gap is null. */
function pageList(page: number, last: number): (number | null)[] {
  const near = [0, page - 1, page, page + 1, last].filter((n) => n >= 0 && n <= last);
  const pages = [...new Set(near)].sort((a, b) => a - b);
  return pages.flatMap((n, i) => (i && n - pages[i - 1] > 1 ? [null, n] : [n]));
}

const range = (start: number, shown: number, total: number) =>
  total ? `${start + 1} to ${Math.min(total, start + shown)} of ${total}` : "0";

/** Reads out what a list now shows. Always on the page, or it would stay silent. */
export function ListNews({ data, what }: { data: Listed | null; what: string }) {
  return (
    <p className="sr-only" role="status">
      {data ? `${what}, ${range(data.start, data.shown, data.total)}` : ""}
    </p>
  );
}

/** What was loaded, which can lag behind the page that was asked for. */
export interface Listed {
  start: number;
  shown: number;
  total: number;
}

export function Pager({
  total,
  size,
  page,
  setPage,
  resize,
  shown,
  what,
}: { total: number; shown: number; what: string } & ReturnType<typeof usePages>) {
  const last = Math.max(0, Math.ceil(total / size) - 1);
  return (
    <div className="pager">
      <p>{range(page * size, shown, total)}</p>
      <div className="size">
        <span aria-hidden="true">Show</span>
        <Select
          value={String(size)}
          label={`Show, ${what.toLowerCase()} per page`}
          options={SIZES.map((option) => ({ value: String(option), label: String(option) }))}
          onChange={(next) => resize(Number(next))}
        />
      </div>
      {last > 0 ? (
        <nav aria-label={`${what}, pages`}>
          <button type="button" className="btn" aria-disabled={page === 0} onClick={() => page > 0 && setPage(page - 1)}>
            Back
          </button>
          {pageList(page, last).map((n, i) =>
            n === null ? (
              <span key={`gap${i}`} className="number" aria-hidden="true">
                …
              </span>
            ) : (
              <button
                key={n}
                type="button"
                className="number"
                aria-label={`Page ${n + 1}`}
                aria-current={n === page ? "page" : undefined}
                onClick={() => setPage(n)}
              >
                {n + 1}
              </button>
            ),
          )}
          <button type="button" className="btn" aria-disabled={page >= last} onClick={() => page < last && setPage(page + 1)}>
            Next
          </button>
        </nav>
      ) : null}
    </div>
  );
}
