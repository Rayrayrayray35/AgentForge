import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Info,
  X,
} from "lucide-react";

type ToastTone = "success" | "error" | "info" | "warning";
interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
}
type Notify = (message: string, tone?: ToastTone) => void;

const ToastContext = createContext<Notify>(() => undefined);

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(0);
  const timers = useRef(new Map<number, number>());

  const dismiss = useCallback((id: number) => {
    setItems((list) => list.filter((item) => item.id !== id));
    const timer = timers.current.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timers.current.delete(id);
    }
  }, []);

  const notify = useCallback<Notify>(
    (message, tone = "info") => {
      const id = ++next.current;
      setItems((list) => [...list.slice(-3), { id, message, tone }]);
      const timer = window.setTimeout(
        () => dismiss(id),
        tone === "error" ? 5200 : 3400,
      );
      timers.current.set(id, timer);
    },
    [dismiss],
  );

  useEffect(() => {
    const map = timers.current;
    return () => {
      map.forEach((timer) => window.clearTimeout(timer));
      map.clear();
    };
  }, []);

  return (
    <ToastContext.Provider value={notify}>
      {children}
      <div className="toast-host" aria-live="polite" aria-atomic="false">
        {items.map((item) => {
          const Icon =
            item.tone === "success"
              ? CheckCircle2
              : item.tone === "error" || item.tone === "warning"
                ? AlertTriangle
                : Info;
          return (
            <div
              key={item.id}
              className={"toast " + item.tone}
              role={item.tone === "error" ? "alert" : "status"}
            >
              <Icon />
              <span>{item.message}</span>
              <button
                type="button"
                className="toast-close"
                aria-label="关闭通知"
                onClick={() => dismiss(item.id)}
              >
                <X />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export interface ConfirmOptions {
  title: string;
  message?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "primary" | "danger";
}

type ConfirmFn = (options: ConfirmOptions) => Promise<boolean>;
interface ConfirmEntry {
  id: number;
  options: ConfirmOptions;
  resolve: (ok: boolean) => void;
}

const ConfirmContext = createContext<ConfirmFn>(() => Promise.resolve(false));

export function useConfirm() {
  return useContext(ConfirmContext);
}

function ConfirmDialog({
  entry,
  onSettle,
}: {
  entry: ConfirmEntry;
  onSettle: (ok: boolean) => void;
}) {
  const { options } = entry;
  const dialogRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);
  const danger = options.tone === "danger";

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const target = danger ? cancelRef.current : confirmRef.current;
    target?.focus();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, [danger]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onSettle(false);
        return;
      }
      if (event.key !== "Tab") return;
      const nodes = dialogRef.current?.querySelectorAll<HTMLElement>(
        "button:not(:disabled)",
      );
      if (!nodes || nodes.length === 0) return;
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onSettle]);

  const Icon = danger ? AlertTriangle : Info;

  return (
    <div
      className="alert-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onSettle(false);
      }}
    >
      <div
        ref={dialogRef}
        className="alert-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby={options.message ? "confirm-message" : undefined}
      >
        <span className={"alert-icon " + (danger ? "danger" : "info")}>
          <Icon />
        </span>
        <h2 id="confirm-title">{options.title}</h2>
        {options.message && <p id="confirm-message">{options.message}</p>}
        <div className="alert-actions">
          <button
            ref={cancelRef}
            type="button"
            className="secondary"
            onClick={() => onSettle(false)}
          >
            {options.cancelLabel || "取消"}
          </button>
          <button
            ref={confirmRef}
            type="button"
            className={danger ? "danger" : "primary"}
            onClick={() => onSettle(true)}
          >
            {options.confirmLabel || "确认"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [active, setActive] = useState<ConfirmEntry | null>(null);
  const activeRef = useRef<ConfirmEntry | null>(null);
  const queue = useRef<ConfirmEntry[]>([]);
  const next = useRef(0);

  const confirm = useCallback<ConfirmFn>(
    (options) =>
      new Promise((resolve) => {
        const entry = { id: ++next.current, options, resolve };
        if (activeRef.current) {
          queue.current.push(entry);
          return;
        }
        activeRef.current = entry;
        setActive(entry);
      }),
    [],
  );

  const settle = useCallback((ok: boolean) => {
    const current = activeRef.current;
    if (!current) return;
    current.resolve(ok);
    const nextEntry = queue.current.shift() ?? null;
    activeRef.current = nextEntry;
    setActive(nextEntry);
  }, []);

  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {active && (
        <ConfirmDialog key={active.id} entry={active} onSettle={settle} />
      )}
    </ConfirmContext.Provider>
  );
}

async function writeClipboard(text: string) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch {
      // 剪贴板权限不可用时回退到 execCommand
    }
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  if (!ok) throw new Error("copy failed");
}

export function CopyButton({
  value,
  label,
  compact,
  title,
}: {
  value: string;
  label?: string;
  compact?: boolean;
  title?: string;
}) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(
    () => () => {
      if (timer.current !== undefined) window.clearTimeout(timer.current);
    },
    [],
  );

  async function copy() {
    try {
      await writeClipboard(value);
      setCopied(true);
      toast("已复制到剪贴板", "success");
      if (timer.current !== undefined) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      toast("复制失败，请手动选择文本复制", "error");
    }
  }

  const text = label || "复制";
  return (
    <button
      type="button"
      className={
        "copy-button" + (compact ? " compact" : "") + (copied ? " copied" : "")
      }
      onClick={() => void copy()}
      aria-label={text}
      title={title || text}
    >
      {copied ? <Check /> : <Copy />}
      {!compact && <span>{copied ? "已复制" : text}</span>}
    </button>
  );
}

export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  count?: number;
  icon?: ReactNode;
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  ariaLabel,
  className,
}: {
  value: T;
  options: SegmentedOption<T>[];
  onChange: (value: T) => void;
  ariaLabel: string;
  className?: string;
}) {
  return (
    <div
      className={"segmented" + (className ? " " + className : "")}
      role="group"
      aria-label={ariaLabel}
    >
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.icon}
          <span>{option.label}</span>
          {option.count !== undefined && (
            <span className="segment-count">{option.count}</span>
          )}
        </button>
      ))}
    </div>
  );
}

const skeletonWidths = [92, 78, 86, 64, 72];

export function Skeleton({
  lines = 4,
  className,
}: {
  lines?: number;
  className?: string;
}) {
  return (
    <div
      className={"skeleton-lines" + (className ? " " + className : "")}
      role="status"
      aria-label="正在加载"
    >
      {Array.from({ length: lines }, (_, index) => (
        <span
          key={index}
          className="skeleton"
          style={{ width: skeletonWidths[index % skeletonWidths.length] + "%" }}
        />
      ))}
    </div>
  );
}

export function BrandMark({ size = 24 }: { size?: number }) {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg width={size} height={size} viewBox="0 0 36 36" fill="none">
        <path fill="currentColor" d="M18 1 35 10 18 19 1 10Z" />
        <path
          fill="currentColor"
          opacity=".62"
          d="m1 18 5-3 12 6.4L30 15l5 3-17 9Z"
        />
        <path
          fill="currentColor"
          opacity=".38"
          d="m1 26 5-3 12 6.4L30 23l5 3-17 9Z"
        />
      </svg>
    </span>
  );
}
