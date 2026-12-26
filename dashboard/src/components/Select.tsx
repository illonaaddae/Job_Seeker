/** A dropdown drawn in the product's own style.
 *
 * It keeps what a native one does for the keyboard and screen readers: the
 * button keeps focus and points at the marked option, arrows, Home, End and
 * typing move the mark, Enter chooses and Escape leaves it as it was.
 */
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { Icon } from "./Icons";

export interface Choice {
  value: string;
  label: string;
}

const GAP = 6;
const EDGE = 12;
const TALLEST = 320;

export function Select({
  value,
  options,
  onChange,
  id,
  label,
  labelledBy,
  placeholder = "Choose one",
  className = "",
  busy = false,
}: {
  value: string;
  options: Choice[];
  onChange: (value: string) => void;
  id?: string;
  /** Its name, when there is no visible label to point `labelledBy` at. */
  label?: string;
  labelledBy?: string;
  placeholder?: string;
  className?: string;
  /** Being saved. It keeps focus but does not open, so choices cannot overlap. */
  busy?: boolean;
}) {
  const base = useId();
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const typed = useRef({ text: "", at: 0 });
  const [open, setOpen] = useState(false);
  const [mark, setMark] = useState(0);
  const chosen = options.findIndex((option) => option.value === value);
  const last = options.length - 1;

  function show(at = Math.max(0, chosen)) {
    if (busy) return;
    setMark(at);
    setOpen(true);
  }

  function choose(index: number) {
    setOpen(false);
    const next = options[index];
    if (next && next.value !== value) onChange(next.value);
  }

  // In the top layer, so a card or the side panel cannot cut it off.
  useLayoutEffect(() => {
    const popup = list.current;
    const anchor = button.current;
    if (!open || !popup || !anchor) return;
    const place = () => {
      const box = anchor.getBoundingClientRect();
      if (box.bottom < 0 || box.top > window.innerHeight) return setOpen(false);
      const below = window.innerHeight - box.bottom - GAP - EDGE;
      const above = box.top - GAP - EDGE;
      const wanted = Math.min(TALLEST, popup.scrollHeight + 2);
      const up = below < wanted && above > below;
      const width = Math.max(box.width, 120);
      popup.style.width = `${width}px`;
      popup.style.left = `${Math.max(EDGE, Math.min(box.left, window.innerWidth - width - EDGE))}px`;
      popup.style.maxHeight = `${Math.min(TALLEST, up ? above : below)}px`;
      popup.style.top = up ? "auto" : `${box.bottom + GAP}px`;
      popup.style.bottom = up ? `${window.innerHeight - box.top + GAP}px` : "auto";
    };
    popup.showPopover();
    place();
    const away = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!popup.contains(target) && !anchor.contains(target)) setOpen(false);
    };
    window.addEventListener("resize", place);
    document.addEventListener("scroll", place, true);
    document.addEventListener("pointerdown", away);
    return () => {
      window.removeEventListener("resize", place);
      document.removeEventListener("scroll", place, true);
      document.removeEventListener("pointerdown", away);
    };
  }, [open]);

  useEffect(() => {
    if (open) list.current?.children[mark]?.scrollIntoView({ block: "nearest" });
  }, [open, mark]);

  /** The next option starting with what was typed. The same letter again moves on. */
  function find(letter: string) {
    const now = Date.now();
    const text = now - typed.current.at < 700 ? typed.current.text + letter : letter;
    typed.current = { text, at: now };
    const repeated = [...text].every((c) => c === text[0]);
    const wanted = repeated ? text[0] : text;
    const from = open ? mark : Math.max(0, chosen);
    for (let step = repeated ? 1 : 0; step <= options.length; step += 1) {
      const index = (from + step) % options.length;
      if (options[index].label.toLowerCase().startsWith(wanted)) return show(index);
    }
    if (!open) show();
  }

  function onKeyDown(event: KeyboardEvent) {
    const { key } = event;
    if (event.ctrlKey || event.metaKey) return;
    const typing = key === " " && typed.current.text !== "" && Date.now() - typed.current.at < 700;
    if (key.length === 1 && (key !== " " || typing)) {
      event.preventDefault();
      return find(key.toLowerCase());
    }
    if (!open) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(key)) {
        event.preventDefault();
        show();
      } else if (key === "Home" || key === "End") {
        event.preventDefault();
        show(key === "Home" ? 0 : last);
      }
      return;
    }
    const moves: Record<string, number> = {
      ArrowDown: Math.min(last, mark + 1),
      ArrowUp: Math.max(0, mark - 1),
      PageDown: Math.min(last, mark + 10),
      PageUp: Math.max(0, mark - 10),
      Home: 0,
      End: last,
    };
    if (key === "ArrowUp" && event.altKey) {
      event.preventDefault();
      choose(mark);
    } else if (key in moves) {
      event.preventDefault();
      setMark(moves[key]);
    } else if (key === "Enter" || key === " ") {
      event.preventDefault();
      choose(mark);
    } else if (key === "Escape") {
      // Closes the list only, not the side panel it may be in.
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
    } else if (key === "Tab") {
      choose(mark);
    }
  }

  return (
    <>
      <button
        ref={button}
        id={id}
        type="button"
        role="combobox"
        className={`field select ${className}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? `${base}-list` : undefined}
        aria-activedescendant={open ? `${base}-${mark}` : undefined}
        aria-label={label}
        aria-labelledby={labelledBy}
        aria-disabled={busy || undefined}
        onClick={(event) => {
          // Safari does not focus a button that is clicked, and the keys need it.
          event.currentTarget.focus();
          if (open) setOpen(false);
          else show();
        }}
        onKeyDown={onKeyDown}
        onBlur={() => setOpen(false)}
      >
        <span className={chosen < 0 ? "text-soft" : undefined}>
          {options[chosen]?.label ?? placeholder}
        </span>
        <Icon name="down" size={18} />
      </button>
      {open ? (
        <ul
          ref={list}
          id={`${base}-list`}
          role="listbox"
          className="options"
          popover="manual"
          aria-label={label}
          aria-labelledby={labelledBy}
          // Keeps focus on the button, where the keyboard is.
          onMouseDown={(event) => event.preventDefault()}
        >
          {options.map((option, index) => (
            <li
              key={option.value}
              id={`${base}-${index}`}
              role="option"
              aria-selected={index === chosen}
              data-marked={index === mark || undefined}
              onPointerMove={(event) =>
                event.pointerType === "mouse" && index !== mark && setMark(index)
              }
              onClick={() => choose(index)}
            >
              {option.label}
              {index === chosen ? <Icon name="check" size={18} /> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </>
  );
}
