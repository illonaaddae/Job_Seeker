/** Keeps the keyboard in place when what had focus goes away. */
import { useEffect } from "react";

const CONTROL = "input, select, textarea, button, a[href]";

/** Where to go when `gone` left: its old neighbourhood, or the heading above. */
function nearest(chain: Element[]): HTMLElement | null {
  for (const box of chain) {
    if (!box.isConnected) continue;
    // A row that swapped its button for a form, or the other way round.
    const control = box.matches("li, form") ? box.querySelector<HTMLElement>(CONTROL) : null;
    const target = control ?? box.querySelector<HTMLElement>("h1, h2, h3");
    if (target) return target;
  }
  return null;
}

/**
 * Approving, answering or skipping something removes the button that was
 * pressed, and the browser then drops focus to the top of the page. This puts it
 * on the nearest thing that is still there.
 */
export function useFocusKeeper() {
  useEffect(() => {
    let last: HTMLElement | null = null;
    let chain: Element[] = [];
    const lost = () => document.activeElement === document.body && last !== null;
    const off = (element: HTMLElement) => element.matches(":disabled");

    const onFocus = (event: FocusEvent) => {
      const target = event.target as HTMLElement;
      last = target.closest("main, dialog") ? target : null;
      chain = [];
      for (let box = target.parentElement; last && box; box = box.parentElement) {
        chain.push(box);
        if (box.matches("main, dialog")) break;
      }
    };
    // Clicking on empty space is a choice, not a loss.
    const onBlur = () => {
      const left = last;
      window.setTimeout(() => {
        if (left && left === last && lost() && left.isConnected && !off(left)) last = null;
      });
    };
    const observer = new MutationObserver(() => {
      if (!lost() || !last) return;
      if (last.isConnected) {
        // Buttons are switched off while they work. Wait, then give focus back.
        if (!off(last)) last.focus({ preventScroll: true });
        return;
      }
      const target = nearest(chain);
      if (!target) return;
      if (!target.matches(CONTROL)) target.tabIndex = -1;
      target.focus({ preventScroll: true });
    });
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", onBlur);
    observer.observe(document.body, {
      subtree: true,
      childList: true,
      attributeFilter: ["disabled"],
    });
    return () => {
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", onBlur);
      observer.disconnect();
    };
  }, []);
}
