// UI primitives. Deliberately few: button, dot/status, segmented control, pill select, drawer, JSON block, markdown.
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { marked } from "marked";
import DOMPurify from "dompurify";
import { Check, ChevronDown, X } from "lucide-react";

export type Tone = "fault" | "recover" | "ok" | "accent" | "muted";

export function Dot({ tone, hollow }: { tone?: Tone; hollow?: boolean }) {
  return <span className={`dot ${tone ?? ""} ${hollow ? "hollow" : ""}`} />;
}

export function Status({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={`status ${tone}`}>
      <Dot tone={tone === "muted" ? undefined : tone} />
      {children}
    </span>
  );
}

export function Segmented<T extends string>({ value, options, onChange }: {
  value: T; options: [T, string][]; onChange: (v: T) => void;
}) {
  return (
    <div className="seg" role="tablist">
      {options.map(([v, label]) => (
        <button key={v} className={v === value ? "on" : ""} onClick={() => onChange(v)} role="tab" aria-selected={v === value}>
          {label}
        </button>
      ))}
    </div>
  );
}

function useClickOutside(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const on = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) close(); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    document.addEventListener("mousedown", on);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", on); document.removeEventListener("keydown", key); };
  }, [open]);
  return ref;
}

export type Opt<T> = { value: T; label: string; sub?: string };

/** Low-key pill that opens a small menu. `multi` keeps the menu open and toggles values. */
export function PillSelect<T extends string>({ label, display, options, value, onChange, multi, armed, head, down }: {
  label: string; display: string; options: Opt<T>[]; value: T | T[]; onChange: (v: any) => void;
  multi?: boolean; armed?: boolean; head?: string; down?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const ref = useClickOutside(open, () => setOpen(false));
  const selected = (v: T) => (Array.isArray(value) ? value.includes(v) : value === v);
  return (
    <div className="pill-wrap" ref={ref}>
      <button type="button" className={`pill ${armed ? "armed" : ""}`} onClick={() => setOpen(!open)}>
        {label} <b>{display}</b> <ChevronDown />
      </button>
      {open && (
        <div className={`pop ${down ? "down" : ""}`}>
          {head && <div className="pop-head">{head}</div>}
          {options.map((o) => (
            <div key={o.value} className="opt" onClick={() => {
              if (multi && Array.isArray(value)) onChange(selected(o.value) ? value.filter((x) => x !== o.value) : [...value, o.value]);
              else { onChange(o.value); setOpen(false); }
            }}>
              <span className="check">{selected(o.value) && <Check />}</span>
              <span>
                <div className="opt-main">{o.label}</div>
                {o.sub && <div className="opt-sub">{o.sub}</div>}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Drawer({ title, sub, onClose, children, wide }: {
  title: ReactNode; sub?: ReactNode; onClose: () => void; children: ReactNode; wide?: boolean;
}) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className={`drawer ${wide ? "wide" : ""}`} role="dialog">
        <div className="drawer-head">
          <h3>{title}</h3>
          {sub && <span className="t3 small">{sub}</span>}
          <span className="grow" />
          <button className="btn ghost icon" onClick={onClose} aria-label="关闭"><X /></button>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}

/** JSON with light syntax colouring (keys, strings, numbers, booleans). */
export function Json({ value }: { value: unknown }) {
  let text: string;
  if (typeof value === "string") {
    try { text = JSON.stringify(JSON.parse(value), null, 2); } catch { text = value; }
  } else text = JSON.stringify(value, null, 2);
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const html = esc(text ?? "").replace(
    /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?)/g,
    (m, str, colon, bool, num) =>
      str ? (colon ? `<span class="k">${str}</span>${colon}` : `<span class="s">${str}</span>`)
        : bool ? `<span class="b">${bool}</span>` : num ? `<span class="n">${num}</span>` : m,
  );
  return <pre className="code" dangerouslySetInnerHTML={{ __html: html }} />;
}

export function Markdown({ text }: { text: string }) {
  const html = DOMPurify.sanitize(marked.parse(text || "", { async: false, breaks: true }) as string);
  return <div className="md" dangerouslySetInnerHTML={{ __html: html }} />;
}

export function fmtTok(n?: number) {
  if (n === undefined || n === null || !isFinite(n)) return "—";
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(Math.round(n));
}

export function pct(x?: number) {
  if (x === undefined || x === null || !isFinite(x)) return "—";
  return `${(x * 100).toFixed(1)}%`;
}
