"use client";

import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";
import { addDays, formatDay, today } from "@/lib/dates";
import { formatMoney, formatRounded, parseRupees, toRupeeInput } from "@/lib/money";
import { useChange, useSummary } from "@/lib/queries";
import type { PlannedEvent } from "@/lib/types";

import { Button, EmptyState, ErrorNote, Loading, Meter, MoneyField, Sheet, TextField } from "./ui";

const DEFAULT_DAYS_AHEAD = 30;

export function EventList() {
  const summary = useSummary();
  const [editing, setEditing] = useState<PlannedEvent | "new" | null>(null);

  if (!summary.data) {
    return summary.error ? <ErrorNote error={summary.error} /> : <Loading />;
  }

  const events = summary.data.status.events.toSorted((first, second) =>
    first.event_date.localeCompare(second.event_date),
  );
  const cycleEnd = summary.data.status.cycle.end;
  return (
    <div className="space-y-4">
      {events.length === 0 ? (
        <EmptyState title="Nothing coming up">
          Add a trip, festival or birthday, and a little is set aside every day until then.
        </EmptyState>
      ) : (
        <ul className="divide-y divide-mint rounded-sheet bg-paper px-5">
          {events.map((event) => (
            <li key={event.id} className="py-4">
              <EventRow event={event} cycleEnd={cycleEnd} onEdit={() => setEditing(event)} />
            </li>
          ))}
        </ul>
      )}
      <Button look="light" onClick={() => setEditing("new")}>
        Add event
      </Button>

      <Sheet
        title={editing === "new" ? "Add event" : "Edit event"}
        isOpen={editing !== null}
        onClose={() => setEditing(null)}
      >
        <EventForm event={editing === "new" ? null : editing} onDone={() => setEditing(null)} />
      </Sheet>
    </div>
  );
}

interface EventRowProps {
  event: PlannedEvent;
  cycleEnd: string;
  onEdit: () => void;
}

function EventRow({ event, cycleEnd, onEdit }: EventRowProps) {
  const isOver = event.event_date < today();
  const leftover = event.set_aside_paise - event.spent_paise;
  const release = useChange(() =>
    api(`/events/${event.id}`, {
      method: "PATCH",
      body: { estimated_cost_paise: event.spent_paise },
    }),
  );
  return (
    <>
      <button type="button" onClick={onEdit} className="mb-1.5 block w-full text-left">
        <span className="flex justify-between gap-3">
          <span className="font-medium">{event.name}</span>
          <span>{formatDay(event.event_date)}</span>
        </span>
      </button>
      <Meter
        label={`${event.name} set aside`}
        value={event.set_aside_paise}
        max={event.estimated_cost_paise}
        tone="leaf"
      />
      <p className="mt-1.5 text-dusk">
        {formatRounded(event.set_aside_paise)} of {formatRounded(event.estimated_cost_paise)} set
        aside by {formatDay(cycleEnd)}
        {event.spent_paise > 0 && `, ${formatMoney(event.spent_paise)} spent`}
      </p>
      {isOver && leftover > 0 && (
        <Button
          look="quiet"
          className="mt-2"
          isBusy={release.isPending}
          onClick={() => release.mutate(undefined)}
        >
          Event over? Release {formatMoney(leftover)}
        </Button>
      )}
      <ErrorNote error={release.error} />
    </>
  );
}

function EventForm({ event, onDone }: { event: PlannedEvent | null; onDone: () => void }) {
  const [name, setName] = useState(event?.name ?? "");
  const [eventDate, setEventDate] = useState(
    event?.event_date ?? addDays(today(), DEFAULT_DAYS_AHEAD),
  );
  const [cost, setCost] = useState(event ? toRupeeInput(event.estimated_cost_paise) : "");

  const save = useChange(() => {
    const body = {
      name,
      estimated_cost_paise: parseRupees(cost),
      // Unchanged past dates are left out, because the API accepts only upcoming ones.
      ...(eventDate !== event?.event_date && { event_date: eventDate }),
    };
    return event
      ? api(`/events/${event.id}`, { method: "PATCH", body })
      : api("/events", { method: "POST", body });
  }, onDone);
  const remove = useChange(() => api(`/events/${event?.id}`, { method: "DELETE" }), onDone);

  function submit(formEvent: FormEvent) {
    formEvent.preventDefault();
    save.mutate(undefined);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <TextField
        label="Name"
        value={name}
        maxLength={80}
        onChange={(change) => setName(change.target.value)}
        required
      />
      <div className="grid grid-cols-2 gap-3">
        <TextField
          label="Date"
          type="date"
          value={eventDate}
          onChange={(change) => setEventDate(change.target.value)}
          required
        />
        <MoneyField
          label="Expected cost"
          value={cost}
          onChange={(change) => setCost(change.target.value)}
          required
        />
      </div>
      <ErrorNote error={save.error ?? remove.error} />
      <div className="flex gap-3">
        <Button
          type="submit"
          className="flex-1"
          isBusy={save.isPending}
          disabled={parseRupees(cost) === null}
        >
          {event ? "Save changes" : "Add event"}
        </Button>
        {event && (
          <Button look="danger" isBusy={remove.isPending} onClick={() => remove.mutate(undefined)}>
            Delete
          </Button>
        )}
      </div>
    </form>
  );
}
