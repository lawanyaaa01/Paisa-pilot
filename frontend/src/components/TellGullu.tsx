"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Camera, FileText, Mic, Send, Square, Volume2, VolumeX } from "lucide-react";
import { type ChangeEvent, type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { formatRelativeDay, today } from "@/lib/dates";
import { shrinkPhoto } from "@/lib/images";
import { LANGUAGES } from "@/lib/labels";
import { formatMoney } from "@/lib/money";
import { isWorking, useAiTasks, useChange, useDashboard, useFeatures, useUser } from "@/lib/queries";
import { type TellMode, useRobot } from "@/lib/robot";
import type { AiTask, ExpenseDraft, Language, MessageReply } from "@/lib/types";
import { isRecordingSupported, speak, stopSpeaking, useRecorder } from "@/lib/voice";

import { DraftEditor } from "./DraftEditor";
import { Gullu } from "./Gullu";
import { Button, ErrorNote, Sheet, Tabs } from "./ui";

const LANGUAGE_OPTIONS = (Object.keys(LANGUAGES) as Language[]).map((value) => ({
  value,
  label: LANGUAGES[value].label,
}));
const MODES = [
  { value: "story", label: "Tell your day" },
  { value: "bill", label: "Bill or ticket" },
] as const;
const SLOW_AFTER_SECONDS = 12;

interface TellGulluProps {
  mode: TellMode;
  /** The day the story is about. */
  day: string;
  /** Open on an answer that was ready while the sheet was closed. */
  taskId: string | null;
  isOpen: boolean;
  onClose: () => void;
}

export function TellGullu({ isOpen, onClose, ...start }: TellGulluProps) {
  function close() {
    stopSpeaking();
    onClose();
  }
  return (
    <Sheet title="Tell Gullu" isOpen={isOpen} onClose={close}>
      <Conversation {...start} onClose={close} />
    </Sheet>
  );
}

type ConversationProps = Omit<TellGulluProps, "isOpen">;

function Conversation({ mode: firstMode, day, taskId: firstTaskId, onClose }: ConversationProps) {
  const queryClient = useQueryClient();
  const tasks = useAiTasks();
  const [mode, setMode] = useState<TellMode>(firstMode);
  const [sentTask, setSentTask] = useState<AiTask | null>(null);
  const [taskId, setTaskId] = useState(firstTaskId);
  const [savedCount, setSavedCount] = useState<number | null>(null);
  const [isMuted, setIsMuted] = useState(false);

  const task = tasks.data?.find((item) => item.id === taskId) ?? (taskId ? sentTask : null);

  const send = useChange(
    (request: () => Promise<AiTask>) => request(),
    (sent) => {
      setSavedCount(null);
      setSentTask(sent);
      setTaskId(sent.id);
      queryClient.setQueryData<AiTask[]>(["ai-tasks"], (current) => [...(current ?? []), sent]);
    },
  );
  const clear = useChange((id: string) => api(`/ai-tasks/${id}`, { method: "DELETE" }));
  const retry = useChange((id: string) => api(`/ai-tasks/${id}/retries`, { method: "POST" }));

  function finish(count: number | null) {
    if (task) clear.mutate(task.id);
    setTaskId(null);
    setSavedCount(count);
  }

  useSpokenReply(task?.message ?? null, isMuted);

  if (task && isWorking(task)) return <Waiting task={task} onClose={onClose} />;
  if (task?.status === "failed") {
    return (
      <div className="flex flex-col items-center gap-4 text-center">
        <Gullu mood="worried" className="w-28" />
        <p className="max-w-sm text-lg">{task.problem}</p>
        <ErrorNote error={retry.error} />
        <div className="flex flex-wrap justify-center gap-2">
          <Button isBusy={retry.isPending} onClick={() => retry.mutate(task.id)}>
            Try again
          </Button>
          <Button look="quiet" onClick={() => finish(null)}>
            Throw it away
          </Button>
        </div>
      </div>
    );
  }
  if (task) {
    return (
      <Answer
        key={task.id}
        task={task}
        day={day}
        onDone={finish}
        onReply={(text) => {
          // The robot asked something. Its earlier question is remembered on the server.
          clear.mutate(task.id);
          send.mutate(() => api("/messages", { method: "POST", body: { text } }));
        }}
      />
    );
  }

  return (
    <div className="space-y-5">
      {savedCount !== null && <Saved count={savedCount} />}
      <Tabs label="How do you want to tell it?" value={mode} options={MODES} onChange={setMode} />
      {day !== today() && (
        <p className="rounded-control bg-haldi/30 px-3 py-2">
          We are filling in <strong>{formatRelativeDay(day)}</strong>.
        </p>
      )}
      {mode === "story" ? (
        <Story
          isMuted={isMuted}
          onMute={setIsMuted}
          isSending={send.isPending}
          onSend={(request) => send.mutate(request)}
        />
      ) : (
        <BillUpload isSending={send.isPending} onSend={(request) => send.mutate(request)} />
      )}
      <ErrorNote error={send.error} />
    </div>
  );
}

/** Reads a new answer aloud once. If the browser refuses, the text is on screen anyway. */
function useSpokenReply(message: MessageReply | null, isMuted: boolean) {
  const spoken = useRef<string | null>(null);
  useEffect(() => {
    if (!message?.reply || isMuted || spoken.current === message.reply) return;
    spoken.current = message.reply;
    speak(message.reply, message.language).catch(() => undefined);
  }, [message, isMuted]);
}

type SendRequest = (request: () => Promise<AiTask>) => void;

interface StoryProps {
  isMuted: boolean;
  onMute: (isMuted: boolean) => void;
  isSending: boolean;
  onSend: SendRequest;
}

function Story({ isMuted, onMute, isSending, onSend }: StoryProps) {
  const user = useUser();
  const features = useFeatures();
  const [chosenLanguage, setChosenLanguage] = useState<Language | null>(null);
  const [text, setText] = useState("");
  const [problem, setProblem] = useState<unknown>(null);
  const language = chosenLanguage ?? user.data?.language ?? "en";
  const canRecord = Boolean(features.data?.is_ai_available) && isRecordingSupported();

  const sendRecording = useCallback(
    (audio: Blob) => {
      const form = new FormData();
      form.append("file", audio, "message");
      form.append("language", language);
      onSend(() => api("/voice-messages", { method: "POST", body: form }));
    },
    [language, onSend],
  );
  const recorder = useRecorder(sendRecording);

  async function startRecording() {
    stopSpeaking();
    setProblem(null);
    try {
      await recorder.start();
    } catch (error) {
      setProblem(error);
    }
  }

  function sendText(event: FormEvent) {
    event.preventDefault();
    onSend(() => api("/messages", { method: "POST", body: { text, language } }));
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <div className="flex-1">
          <Tabs
            label="Language"
            value={language}
            options={LANGUAGE_OPTIONS}
            onChange={setChosenLanguage}
          />
        </div>
        <button
          type="button"
          aria-pressed={isMuted}
          aria-label="Mute spoken replies"
          onClick={() => {
            stopSpeaking();
            onMute(!isMuted);
          }}
          className="grid size-11 place-items-center rounded-full hover:bg-mint"
        >
          {isMuted ? <VolumeX aria-hidden /> : <Volume2 aria-hidden />}
        </button>
      </div>

      {canRecord && (
        <div className="flex flex-col items-center text-center">
          <button
            type="button"
            onClick={() => (recorder.isRecording ? recorder.stop() : void startRecording())}
            disabled={isSending}
            aria-label={recorder.isRecording ? "Stop and send" : "Start speaking"}
            className="relative m-3 grid size-24 place-items-center rounded-full bg-haldi text-jamun disabled:opacity-50"
          >
            {recorder.isRecording && (
              <span
                aria-hidden
                className="absolute inset-0 animate-listening rounded-full border-4 border-haldi"
              />
            )}
            {recorder.isRecording ? (
              <Square size={34} fill="currentColor" aria-hidden />
            ) : (
              <Mic size={40} aria-hidden />
            )}
          </button>
          <p role="status" className="min-h-6">
            {recorder.isRecording
              ? "I am listening. Take your time, and tap when you are done."
              : "Tap and tell me everything, from the first chai to the last auto."}
          </p>
        </div>
      )}

      <form onSubmit={sendText} className="space-y-3">
        <label className="block">
          <span className="mb-1 block font-medium">{canRecord ? "Or write it" : "Write it"}</span>
          <textarea
            lang={language}
            value={text}
            onChange={(event) => setText(event.target.value)}
            maxLength={2000}
            rows={3}
            placeholder={LANGUAGES[language].hint}
            className="w-full rounded-control border border-dusk/50 bg-white p-3 placeholder:text-dusk"
          />
        </label>
        <Button type="submit" className="w-full" isBusy={isSending} disabled={!text.trim()}>
          <Send size={20} aria-hidden /> Send
        </Button>
      </form>
      <ErrorNote error={problem} />
    </div>
  );
}

function BillUpload({ isSending, onSend }: { isSending: boolean; onSend: SendRequest }) {
  const features = useFeatures();

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    onSend(async () => {
      const form = new FormData();
      form.append("file", await shrinkPhoto(file), "bill");
      return api("/receipts", { method: "POST", body: form });
    });
  }

  if (features.data && !features.data.is_ai_available) {
    return <p>Reading bills needs a Gemini key on the server. You can still type them in.</p>;
  }
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <FileButton
          icon={<Camera size={30} aria-hidden />}
          label="Take a photo"
          accept="image/*"
          capture
          isDisabled={isSending}
          onChange={chooseFile}
        />
        <FileButton
          icon={<FileText size={30} aria-hidden />}
          label="Choose a photo or PDF"
          accept="image/jpeg,image/png,image/webp,application/pdf"
          isDisabled={isSending}
          onChange={chooseFile}
        />
      </div>
      <p className="text-dusk">
        Restaurant bills, metro and movie tickets, shopping receipts, even a bank statement. PDFs
        can be up to 4 MB. Google Gemini reads the picture, so hide account numbers first.
      </p>
    </div>
  );
}

interface FileButtonProps {
  icon: React.ReactNode;
  label: string;
  accept: string;
  capture?: boolean;
  isDisabled: boolean;
  onChange: (event: ChangeEvent<HTMLInputElement>) => void;
}

function FileButton({ icon, label, accept, capture, isDisabled, onChange }: FileButtonProps) {
  return (
    <label className="flex min-h-28 cursor-pointer flex-col items-center justify-center gap-2 rounded-sheet bg-mint p-4 text-center font-semibold hover:bg-mint-deep has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-rani">
      {icon}
      {label}
      <input
        type="file"
        accept={accept}
        capture={capture ? "environment" : undefined}
        disabled={isDisabled}
        onChange={onChange}
        className="sr-only"
      />
    </label>
  );
}

/** Slow models are fine: the person can leave, and the robot calls them back. */
function Waiting({ task, onClose }: { task: AiTask; onClose: () => void }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const startedAt = Date.parse(task.created_at);
    const timer = setInterval(
      () => setSeconds(Math.max(0, Math.round((Date.now() - startedAt) / 1000))),
      1000,
    );
    return () => clearInterval(timer);
  }, [task.created_at]);

  const isSlow = seconds > SLOW_AFTER_SECONDS;
  return (
    <div className="flex flex-col items-center gap-4 pt-6 text-center">
      <Gullu mood="thinking" className="w-32" />
      <p role="status" className="text-xl font-semibold">
        {task.kind === "bill" && "Reading your bill…"}
        {task.kind === "voice" && "Listening to your day again…"}
        {task.kind === "message" && "Working it out…"}
      </p>
      <p className="max-w-sm text-dusk">
        {isSlow
          ? `Gemini is slow right now (${seconds} seconds so far). It is safe with me. Close this and carry on, and I will call you when it is ready.`
          : "You do not have to wait here."}
      </p>
      <Button look="quiet" onClick={onClose}>
        Carry on, call me later
      </Button>
    </div>
  );
}

interface AnswerProps {
  task: AiTask;
  day: string;
  onDone: (savedCount: number | null) => void;
  onReply: (text: string) => void;
}

function Answer({ task, day, onDone, onReply }: AnswerProps) {
  const robot = useRobot();
  const { message, bill } = task;
  const drafts = (message?.expense_drafts ?? bill?.expense_drafts ?? []).map((draft) =>
    moveToDay(draft, day),
  );
  const hasNothing = drafts.length === 0;

  return (
    <div className="space-y-4">
      {message?.transcript && (
        <p lang={message.language} className="text-dusk">
          You said: “{message.transcript}”
        </p>
      )}
      <div className="flex items-start gap-3">
        <Gullu mood={message?.is_question ? "curious" : "happy"} className="w-16" />
        <p lang={message?.language} className="text-xl leading-snug font-medium">
          {message?.reply ??
            (hasNothing
              ? "I could not find an amount in this. Try a sharper photo."
              : "Here is what I read. Is it right?")}
        </p>
      </div>
      {message?.interpreted_by === "offline_rules" && !hasNothing && (
        <p className="rounded-control bg-haldi/30 px-3 py-2 text-base">
          Gemini was not free, so I read this with my own simple rules. Please check it.
        </p>
      )}

      <DraftEditor
        drafts={drafts}
        source={bill ? "receipt" : task.kind === "voice" ? "voice" : "text"}
        receiptId={bill?.receipt_id ?? undefined}
        onSaved={onDone}
      />
      {message && <OtherAnswers message={message} day={day} onDone={() => onDone(null)} />}
      {message?.goal_draft && (
        <Button
          look="action"
          className="w-full"
          onClick={() => {
            onDone(null);
            if (message.goal_draft) robot.planGoal(message.goal_draft);
          }}
        >
          Check this goal
        </Button>
      )}
      {message?.is_question && hasNothing && <FollowUp onReply={onReply} />}
      <Button look="quiet" className="w-full" onClick={() => onDone(null)}>
        {hasNothing ? "Tell something else" : "Do not save"}
      </Button>
    </div>
  );
}

/** A story told about another day belongs to that day, unless it named its own. */
function moveToDay(draft: ExpenseDraft, day: string): ExpenseDraft {
  return draft.spent_on === today() ? { ...draft, spent_on: day } : draft;
}

function OtherAnswers({
  message,
  day,
  onDone,
}: {
  message: MessageReply;
  day: string;
  onDone: () => void;
}) {
  const saveIncome = useChange(
    () =>
      api("/users/me", { method: "PATCH", body: { monthly_income_paise: message.income_paise } }),
    onDone,
  );
  const emptyDay = message.no_spend_day === today() ? day : message.no_spend_day;
  const markEmpty = useChange(() => api(`/no-spend-days/${emptyDay}`, { method: "PUT" }), onDone);

  return (
    <>
      {message.income_paise !== null && message.income_paise !== undefined && (
        <Button
          look="action"
          className="w-full"
          isBusy={saveIncome.isPending}
          onClick={() => saveIncome.mutate(undefined)}
        >
          Save {formatMoney(message.income_paise)} a month
        </Button>
      )}
      {emptyDay && (
        <Button
          look="action"
          className="w-full"
          isBusy={markEmpty.isPending}
          onClick={() => markEmpty.mutate(undefined)}
        >
          Yes, nothing spent {formatRelativeDay(emptyDay).toLowerCase()}
        </Button>
      )}
      <ErrorNote error={saveIncome.error ?? markEmpty.error} />
    </>
  );
}

function FollowUp({ onReply }: { onReply: (text: string) => void }) {
  const [text, setText] = useState("");
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onReply(text);
      }}
      className="flex gap-2"
    >
      <label className="flex-1">
        <span className="sr-only">Your answer</span>
        <input
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Your answer"
          className="min-h-11 w-full rounded-control border border-dusk/50 bg-white px-3 placeholder:text-dusk"
        />
      </label>
      <Button type="submit" disabled={!text.trim()}>
        Send
      </Button>
    </form>
  );
}

function Saved({ count }: { count: number }) {
  const dashboard = useDashboard();
  const goal = dashboard.data?.goals.find((item) => !item.is_reached);
  const today = dashboard.data?.days[0];
  const moved = today?.goal_days;
  return (
    <div role="status" className="flex items-center gap-3 rounded-sheet bg-mint p-3">
      <Gullu mood="cheering" className="w-16" />
      <p className="text-lg font-medium">
        {count === 1 ? "Saved." : `Saved all ${count}.`}{" "}
        {!dashboard.isFetching && goal && moved
          ? moved > 0
            ? `A light day so far: ${goal.name} is ${moved} days closer.`
            : `${goal.name} moved ${Math.abs(moved)} days away. Tomorrow is a new day.`
          : "Your numbers are up to date."}
      </p>
    </div>
  );
}
