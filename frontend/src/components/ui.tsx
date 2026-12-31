"use client";

import { X } from "lucide-react";
import { type ComponentProps, type ReactNode, useEffect, useId, useRef } from "react";

import { messageFrom } from "@/lib/api";

const BUTTON_STYLES = {
  primary: "bg-jamun text-paper hover:bg-jamun/90",
  action: "bg-haldi text-jamun hover:bg-haldi/90",
  quiet: "bg-mint/60 text-jamun hover:bg-mint",
  /** For buttons that sit on the page background instead of a sheet. */
  light: "bg-paper text-jamun hover:bg-paper/70",
  onDark: "text-paper hover:bg-jamun-light",
  danger: "text-chilli hover:bg-chilli/10",
} as const;

interface ButtonProps extends ComponentProps<"button"> {
  look?: keyof typeof BUTTON_STYLES;
  isBusy?: boolean;
}

export function Button({
  look = "primary",
  isBusy = false,
  className = "",
  type = "button",
  disabled,
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || isBusy}
      aria-busy={isBusy}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-control px-4 font-semibold transition-colors disabled:opacity-60 ${BUTTON_STYLES[look]} ${className}`}
      {...props}
    >
      {isBusy ? "One moment…" : children}
    </button>
  );
}

const CONTROL_STYLE =
  "min-h-11 w-full rounded-control border border-dusk/50 bg-white px-3 text-jamun placeholder:text-dusk";

interface TextFieldProps extends ComponentProps<"input"> {
  label: string;
  hint?: string;
  prefix?: string;
}

export function TextField({ label, hint, prefix, className = "", ...props }: TextFieldProps) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-medium">
        {label}
      </label>
      <div className="relative">
        {prefix && (
          <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-dusk">
            {prefix}
          </span>
        )}
        <input
          id={id}
          aria-describedby={hint ? `${id}-hint` : undefined}
          className={`${CONTROL_STYLE} ${prefix ? "pl-7" : ""}`}
          {...props}
        />
      </div>
      {hint && (
        <p id={`${id}-hint`} className="mt-1 text-base text-dusk">
          {hint}
        </p>
      )}
    </div>
  );
}

export function MoneyField(props: Omit<TextFieldProps, "prefix" | "inputMode">) {
  return <TextField prefix="₹" inputMode="decimal" autoComplete="off" {...props} />;
}

interface SelectFieldProps<Value extends string> {
  label: string;
  value: Value;
  options: ReadonlyArray<{ value: Value; label: string }>;
  onChange: (value: Value) => void;
  className?: string;
}

export function SelectField<Value extends string>({
  label,
  value,
  options,
  onChange,
  className = "",
}: SelectFieldProps<Value>) {
  const id = useId();
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-medium">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value as Value)}
        className={CONTROL_STYLE}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  );
}

interface TabsProps<Value extends string> {
  label: string;
  value: Value;
  options: ReadonlyArray<{ value: Value; label: string }>;
  onChange: (value: Value) => void;
}

export function Tabs<Value extends string>({ label, value, options, onChange }: TabsProps<Value>) {
  return (
    <div role="group" aria-label={label} className="flex gap-1 rounded-control bg-mint-deep/60 p-1">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className="min-h-10 flex-1 rounded-lg px-3 font-medium text-jamun aria-pressed:bg-paper aria-pressed:font-semibold"
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

interface SheetProps {
  title: string;
  isOpen: boolean;
  onClose: () => void;
  children: ReactNode;
}

/** A native dialog, so focus is trapped and Escape closes it without extra code. */
export function Sheet({ title, isOpen, onClose, children }: SheetProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    if (isOpen && !dialog.current?.open) dialog.current?.showModal();
    if (!isOpen && dialog.current?.open) dialog.current.close();
  }, [isOpen]);

  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(event) => {
        if (event.target === dialog.current) dialog.current.close();
      }}
      className="mx-auto mt-auto mb-0 max-h-[92dvh] w-full max-w-lg rounded-t-sheet bg-paper text-jamun sm:my-auto sm:rounded-sheet"
    >
      {isOpen && (
        <div className="p-5 pb-8">
          <header className="mb-4 flex items-center justify-between gap-4">
            <h2 id={titleId} className="text-2xl">
              {title}
            </h2>
            <button
              type="button"
              aria-label="Close"
              onClick={() => dialog.current?.close()}
              className="-mr-2 grid size-11 place-items-center rounded-full hover:bg-mint/60"
            >
              <X aria-hidden />
            </button>
          </header>
          {children}
        </div>
      )}
    </dialog>
  );
}

interface MeterProps {
  label: string;
  value: number;
  max: number;
  tone?: "jamun" | "leaf" | "chilli";
}

const METER_TONES = { jamun: "bg-jamun", leaf: "bg-leaf", chilli: "bg-chilli" } as const;

export function Meter({ label, value, max, tone = "jamun" }: MeterProps) {
  const share = max > 0 ? value / max : Number(value > 0);
  const percent = Math.min(100, Math.max(0, share * 100));
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuenow={Math.round(percent)}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-2 overflow-hidden rounded-full bg-mint"
    >
      <div
        className={`h-full rounded-full ${METER_TONES[tone]}`}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="rounded-control bg-chilli/10 px-3 py-2 text-chilli">
      {messageFrom(error)}
    </p>
  );
}

interface EmptyStateProps {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}

export function EmptyState({ title, children, action }: EmptyStateProps) {
  return (
    <div className="rounded-sheet bg-paper p-6">
      <h2 className="text-xl">{title}</h2>
      <div className="mt-1 max-w-prose text-dusk">{children}</div>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <p role="status" className="py-10 text-dusk">
      {label}…
    </p>
  );
}

export function PageTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <header className="mb-4 flex min-h-11 flex-wrap items-center justify-between gap-3">
      <h1 className="text-3xl">{children}</h1>
      {action}
    </header>
  );
}
