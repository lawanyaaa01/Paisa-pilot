"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, apiBlob } from "./api";
import { LANGUAGES } from "./labels";
import type { Language } from "./types";

// A day's story has pauses for thinking, so it only stops by itself after a long silence.
const MAX_RECORDING_MS = 180_000;
const SILENCE_MS = 6_000;
const CHECK_EVERY_MS = 100;
const SPEECH_LEVEL = 0.02;
const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];

const MIC_BLOCKED =
  "The microphone is blocked. Allow it in your browser settings, or type instead.";
const MIC_MISSING = "No microphone was found. Type instead.";

export function isRecordingSupported(): boolean {
  return typeof MediaRecorder !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
}

function measureLoudness(analyser: AnalyserNode, samples: Float32Array<ArrayBuffer>): number {
  analyser.getFloatTimeDomainData(samples);
  const sumOfSquares = samples.reduce((sum, sample) => sum + sample * sample, 0);
  return Math.sqrt(sumOfSquares / samples.length);
}

interface ActiveRecording {
  recorder: MediaRecorder;
  release: () => void;
}

/** Records one message. Stops by itself after a long silence, or after 3 minutes. */
export function useRecorder(onRecorded: (audio: Blob) => void) {
  const [isRecording, setIsRecording] = useState(false);
  const active = useRef<ActiveRecording | null>(null);

  const stop = useCallback(() => {
    if (active.current?.recorder.state === "recording") active.current.recorder.stop();
  }, []);

  const cancel = useCallback(() => {
    if (!active.current) return;
    active.current.recorder.onstop = null;
    active.current.release();
    active.current = null;
    setIsRecording(false);
  }, []);

  const start = useCallback(async () => {
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      });
    } catch (error) {
      const isBlocked = error instanceof DOMException && error.name === "NotAllowedError";
      throw new ApiError(0, "microphone", isBlocked ? MIC_BLOCKED : MIC_MISSING);
    }

    const mimeType = RECORDING_TYPES.find((type) => MediaRecorder.isTypeSupported(type));
    const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 32_000 });
    const audioContext = new AudioContext();
    const analyser = audioContext.createAnalyser();
    audioContext.createMediaStreamSource(stream).connect(analyser);

    const samples = new Float32Array(analyser.fftSize);
    const startedAt = Date.now();
    let lastSpeechAt: number | null = null;
    const timer = setInterval(() => {
      const now = Date.now();
      if (measureLoudness(analyser, samples) > SPEECH_LEVEL) lastSpeechAt = now;
      const hasPaused = lastSpeechAt !== null && now - lastSpeechAt > SILENCE_MS;
      if (hasPaused || now - startedAt > MAX_RECORDING_MS) stop();
    }, CHECK_EVERY_MS);

    const release = () => {
      clearInterval(timer);
      stream.getTracks().forEach((track) => track.stop());
      void audioContext.close();
    };

    const chunks: Blob[] = [];
    recorder.ondataavailable = (event) => chunks.push(event.data);
    recorder.onstop = () => {
      release();
      active.current = null;
      setIsRecording(false);
      onRecorded(new Blob(chunks, { type: recorder.mimeType }));
    };
    active.current = { recorder, release };
    recorder.start();
    setIsRecording(true);
  }, [onRecorded, stop]);

  useEffect(() => cancel, [cancel]);

  return { isRecording, start, stop, cancel };
}

let clip: HTMLAudioElement | null = null;

export function stopSpeaking(): void {
  window.speechSynthesis?.cancel();
  clip?.pause();
  clip = null;
}

/**
 * Reads a reply aloud with the device's own voice, which is free and instant. Devices without a
 * Hindi or Marathi voice get audio made by Gemini instead.
 */
export async function speak(text: string, language: Language): Promise<void> {
  stopSpeaking();
  const { speechCode } = LANGUAGES[language];
  const voices = window.speechSynthesis?.getVoices() ?? [];
  const voice =
    voices.find((candidate) => candidate.lang.replace("_", "-") === speechCode) ??
    voices.find((candidate) => candidate.lang.startsWith(language));

  if (voice) {
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    window.speechSynthesis.speak(utterance);
    return;
  }

  const audio = await apiBlob("/speech-clips", { method: "POST", body: { text } });
  const url = URL.createObjectURL(audio);
  clip = new Audio(url);
  clip.onended = () => URL.revokeObjectURL(url);
  await clip.play();
}
