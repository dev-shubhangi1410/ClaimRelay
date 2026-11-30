import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertCircle,
  Check,
  Loader2,
  Mic,
  RotateCcw,
  Send,
  Square,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { createUuid, saveCaseAccess, sendConversationTurn, synthesizeSpeech, transcribeAudio } from "../api/client";
import type {
  CaseSnapshot,
  ConfirmationChallenge,
  ConversationTurnResponse,
  PreferredLanguage,
  UiAction,
  VoiceDockState,
} from "../types/contract";

interface VoiceDockProps {
  snapshot: CaseSnapshot | null;
  language: PreferredLanguage;
  mode?: "desktop" | "mobile";
  onboarding?: boolean;
  onSnapshotUpdate: (snapshot: CaseSnapshot) => void;
  onUiAction: (action: UiAction) => void;
  onNotice: (message: string) => void;
}

export function VoiceDock({
  snapshot,
  language,
  mode = "desktop",
  onboarding = false,
  onSnapshotUpdate,
  onUiAction,
  onNotice,
}: VoiceDockProps) {
  const [dockState, setDockState] = useState<VoiceDockState>("idle");
  const [transcript, setTranscript] = useState("");
  const [inputSource, setInputSource] = useState<"speech" | "manual">("manual");
  const [responseText, setResponseText] = useState("");
  const [clarificationQuestion, setClarificationQuestion] = useState<string | null>(null);
  const [pendingConfirmation, setPendingConfirmation] = useState<ConfirmationChallenge | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [speechKeyMissing, setSpeechKeyMissing] = useState(false);
  const [lastAudioBase64, setLastAudioBase64] = useState<string | null>(null);
  const [lastAudioMime, setLastAudioMime] = useState<string>("audio/wav");
  const [messages, setMessages] = useState<Array<{ role: "user" | "assistant"; text: string }>>([]);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const chatScrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) window.clearInterval(timerRef.current);
      if (audioRef.current) audioRef.current.pause();
    };
  }, []);

  useEffect(() => {
    if (mode === "mobile" && !onboarding && chatScrollRef.current) {
      chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight;
    }
  }, [messages.length, mode, onboarding]);

  function playAudioBase64(b64: string, mime: string) {
    if (audioRef.current) {
      audioRef.current.pause();
    }
    const audio = new Audio(`data:${mime};base64,${b64}`);
    audioRef.current = audio;
    setDockState("speaking");
    audio.onended = () => setDockState("idle");
    audio.onerror = () => setDockState("idle");
    audio.play().catch(() => {
      setDockState("idle");
    });
  }

  async function speakResponse(text: string, lang: PreferredLanguage) {
    if (!autoSpeak || !text.trim()) {
      setDockState("idle");
      return;
    }
    try {
      const tts = await synthesizeSpeech(text, lang);
      if (tts.audio_base64 && tts.mime_type) {
        setLastAudioBase64(tts.audio_base64);
        setLastAudioMime(tts.mime_type);
        playAudioBase64(tts.audio_base64, tts.mime_type);
      } else {
        if (tts.error?.message?.toLowerCase().includes("key not set")) {
          setSpeechKeyMissing(true);
          setAutoSpeak(false);
        }
        setDockState("idle");
      }
    } catch {
      // Per FE BE contract: if TTS fails, state change and response text still remain available.
      setDockState("idle");
    }
  }

  function applyTurnResponse(res: ConversationTurnResponse) {
    if (res.case_access_token && res.snapshot?.case.id) {
      saveCaseAccess(res.snapshot.case.id, res.case_access_token, res.snapshot.profile.display_name);
    }
    if (res.snapshot) {
      onSnapshotUpdate(res.snapshot);
    }
    if (res.ui_action) {
      onUiAction(res.ui_action);
    }
    setResponseText(res.response_text);

    if (res.status === "clarification_required") {
      setClarificationQuestion(res.response_text);
      setPendingConfirmation(null);
    } else if (res.status === "confirmation_required" && res.confirmation) {
      setPendingConfirmation(res.confirmation);
      setClarificationQuestion(null);
    } else {
      setClarificationQuestion(null);
      setPendingConfirmation(null);
    }

    if (res.error) {
      setErrorMessage(res.error.message);
      setDockState("error");
      return;
    }

    setErrorMessage(null);
    setTranscript("");
    speakResponse(res.response_text, res.response_language || language);
  }

  async function submitTurn(
    textToSend: string,
    source: "speech" | "manual",
    confirmationDecision?: { pending_id: string; accepted: boolean }
  ) {
    setDockState("processing");
    setErrorMessage(null);
    let res: ConversationTurnResponse;
    try {
      res = await sendConversationTurn({
        conversation_id: snapshot?.conversation?.id ?? null,
        case_id: snapshot?.case.id ?? null,
        client_turn_id: createUuid(),
        text: textToSend,
        input_source: source,
        expected_case_version: snapshot?.case.version ?? null,
        confirmation: confirmationDecision ?? null,
      });
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not reach the conversation service.";
      setErrorMessage(`${message} Your transcript is preserved.`);
      setDockState("error");
      return;
    }
    setMessages((current) => [
      ...current,
      ...(textToSend ? [{ role: "user" as const, text: textToSend }] : []),
      ...(res.response_text ? [{ role: "assistant" as const, text: res.response_text }] : []),
    ]);
    applyTurnResponse(res);
  }

  async function startRecording() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setErrorMessage("Microphone recording is not supported in this browser. Use text or Wispr Flow dictation.");
      setDockState("error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };

      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        if (timerRef.current) {
          window.clearInterval(timerRef.current);
          timerRef.current = null;
        }
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        setDockState("transcribing");
        try {
          const stt = await transcribeAudio(blob, language);
          if (stt.error || !stt.transcript) {
            setErrorMessage(stt.error?.message || "No speech detected. You can type or dictate below.");
            setDockState("error");
            return;
          }
          setTranscript(stt.transcript);
          setInputSource("speech");
          setDockState("idle");
          onNotice("Transcript ready for review. Edit if needed or press Send.");
        } catch {
          setErrorMessage("Voice transcription failed. Please type or dictate your message.");
          setDockState("error");
        }
      };

      recorder.start();
      setRecordingSeconds(0);
      setErrorMessage(null);
      setDockState("recording");
      timerRef.current = window.setInterval(() => {
        setRecordingSeconds((sec) => {
          if (sec + 1 >= 30) {
            recorder.stop();
            return 30;
          }
          return sec + 1;
        });
      }, 1000);
    } catch {
      setErrorMessage("Microphone permission was denied. You can still type or use Wispr Flow.");
      setDockState("error");
    }
  }

  function stopRecording() {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state === "recording") {
      mediaRecorderRef.current.stop();
    }
  }

  function handleFormSubmit(event: FormEvent) {
    event.preventDefault();
    if (!transcript.trim() || dockState === "processing" || dockState === "transcribing") return;
    submitTurn(transcript.trim(), inputSource);
  }

  const stateLabel: Record<VoiceDockState, string> = {
    idle: "Ready",
    recording: `Recording ${String(recordingSeconds).padStart(2, "0")}s / 30s`,
    transcribing: "Transcribing speech…",
    processing: "Processing intent…",
    speaking: "Speaking response…",
    error: "Attention needed",
  };

  if (mode === "mobile") {
    const busy = dockState === "transcribing" || dockState === "processing";
    return (
      <section className={`m-voice ${onboarding ? "m-voice-onboarding" : "m-voice-conversation"}`} aria-label="Voice conversation">
        {onboarding ? (
          <>
            <div className="m-voice-orb-wrap">
              <button type="button" className={`m-voice-orb ${dockState === "recording" ? "is-recording" : ""}`} onClick={dockState === "recording" ? stopRecording : startRecording} disabled={busy} aria-label={dockState === "recording" ? "Stop recording" : "Tap to speak"}>
                {dockState === "recording" ? <Square size={34} /> : <Mic size={42} />}
                <span>{dockState === "recording" ? "Tap to stop" : "Tap to speak"}</span>
              </button>
            </div>
            <p className="m-voice-state" role="status">{stateLabel[dockState]}</p>
            <button type="button" className="m-type-instead" onClick={() => document.getElementById("voice-transcript-input")?.focus()}>Type instead</button>
          </>
        ) : (
          <div className="m-chat-scroll" ref={chatScrollRef} role="log" aria-label="Conversation" aria-live="polite">
            {messages.length === 0 && <div className="m-chat-bubble assistant">Tell me what you need help with. I’ll help you find your next step.</div>}
            {messages.map((message, index) => <div className={`m-chat-bubble ${message.role}`} key={`${index}-${message.role}`}>{message.text}</div>)}
            {busy && <div className="m-chat-bubble assistant m-chat-typing"><span /><span /><span /></div>}
          </div>
        )}

        <div className="m-voice-bottom">
          {clarificationQuestion && <div className="dock-callout dock-clarify" role="status"><strong>More detail needed:</strong> {clarificationQuestion}</div>}
          {pendingConfirmation && <div className="dock-callout dock-confirm" role="alertdialog" aria-label="Confirm action">
            <strong>Confirm: {pendingConfirmation.summary}</strong>
            <div className="dock-confirm-actions">
              <button type="button" className="confirm-yes" onClick={() => submitTurn("", "manual", { pending_id: pendingConfirmation.pending_id, accepted: true })}><Check size={14} /> Confirm</button>
              <button type="button" className="confirm-no" onClick={() => submitTurn("", "manual", { pending_id: pendingConfirmation.pending_id, accepted: false })}><X size={14} /> Cancel</button>
            </div>
          </div>}
          {errorMessage && <div className="dock-error" role="alert"><AlertCircle size={15} /><span>{errorMessage}</span><button type="button" onClick={() => setErrorMessage(null)} aria-label="Dismiss error"><X size={14} /></button></div>}
          <form className="m-voice-input" onSubmit={handleFormSubmit}>
            {!onboarding && <button type="button" className={`m-chat-mic ${dockState === "recording" ? "is-recording" : ""}`} onClick={dockState === "recording" ? stopRecording : startRecording} disabled={busy} aria-label={dockState === "recording" ? "Stop recording" : "Start voice recording"}>{dockState === "recording" ? <Square size={21} /> : <Mic size={23} />}</button>}
            <input id="voice-transcript-input" type="text" value={transcript} onChange={(event) => { setTranscript(event.target.value); setInputSource("manual"); }} placeholder="Ask, review, or update your claim…" aria-label="Your message" />
            <button type="submit" disabled={!transcript.trim() || busy} aria-label="Send message"><Send size={18} /></button>
          </form>
          <div className="m-voice-tools">
            <button type="button" onClick={() => setAutoSpeak((value) => !value)} aria-label={autoSpeak ? "Mute spoken responses" : "Enable spoken responses"}>{autoSpeak ? <Volume2 size={16} /> : <VolumeX size={16} />}{autoSpeak ? "Voice on" : "Voice off"}</button>
            {lastAudioBase64 && <button type="button" onClick={() => playAudioBase64(lastAudioBase64, lastAudioMime)}><RotateCcw size={15} /> Replay</button>}
          </div>
          {speechKeyMissing && <p className="m-voice-key-note">Speech API key not set. Text still works.</p>}
        </div>
      </section>
    );
  }

  return (
    <section className="voice-dock" aria-label="Persistent voice dock">
      <div className="voice-dock-top">
        <div className="voice-dock-status">
          <span className={`dock-pill dock-${dockState}`}>
            {dockState === "transcribing" || dockState === "processing" ? (
              <Loader2 size={13} className="spin" />
            ) : (
              <span className="dock-dot" />
            )}
            {stateLabel[dockState]}
          </span>
          {dockState === "recording" && (
            <div className="waveform-bars" aria-hidden="true">
              <span /><span /><span /><span /><span />
            </div>
          )}
        </div>

        <div className="voice-dock-controls">
          <button
            type="button"
            className="dock-icon-btn"
            onClick={() => setAutoSpeak((v) => !v)}
            title={autoSpeak ? "Auto-speak enabled" : "Auto-speak muted"}
            aria-label={autoSpeak ? "Mute spoken responses" : "Enable spoken responses"}
          >
            {autoSpeak ? <Volume2 size={15} /> : <VolumeX size={15} />}
          </button>
          {lastAudioBase64 && (
            <button
              type="button"
              className="dock-icon-btn"
              onClick={() => playAudioBase64(lastAudioBase64, lastAudioMime)}
              title="Replay last spoken response"
            >
              <RotateCcw size={14} /> Replay
            </button>
          )}
        </div>
      </div>

      {speechKeyMissing && <div className="dock-callout dock-clarify" role="status">Speech API key not set. Responses remain available as text.</div>}

      {clarificationQuestion && (
        <div className="dock-callout dock-clarify" role="status">
          <strong>Clarification needed:</strong> {clarificationQuestion}
        </div>
      )}

      {pendingConfirmation && (
        <div className="dock-callout dock-confirm" role="alertdialog" aria-label="Confirm action">
          <div>
            <strong>Confirm action:</strong> {pendingConfirmation.summary}
          </div>
          <div className="dock-confirm-actions">
            <button
              type="button"
              className="confirm-yes"
              onClick={() =>
                submitTurn("", "manual", {
                  pending_id: pendingConfirmation.pending_id,
                  accepted: true,
                })
              }
            >
              <Check size={14} /> Confirm
            </button>
            <button
              type="button"
              className="confirm-no"
              onClick={() =>
                submitTurn("", "manual", {
                  pending_id: pendingConfirmation.pending_id,
                  accepted: false,
                })
              }
            >
              <X size={14} /> Cancel
            </button>
          </div>
        </div>
      )}

      {responseText && !pendingConfirmation && (
        <div className="dock-response" aria-live="polite">
          <span className="dock-response-label">ClaimRelay:</span> {responseText}
        </div>
      )}

      {errorMessage && (
        <div className="dock-error" role="alert">
          <AlertCircle size={15} />
          <span>{errorMessage}</span>
          <button type="button" onClick={() => setErrorMessage(null)} aria-label="Dismiss error">
            <X size={14} />
          </button>
        </div>
      )}

      <form className="dock-input-row" onSubmit={handleFormSubmit}>
        {dockState === "recording" ? (
          <button type="button" className="mic-btn recording" onClick={stopRecording} aria-label="Stop recording">
            <Square size={16} /> Stop
          </button>
        ) : (
          <button
            type="button"
            className="mic-btn"
            onClick={startRecording}
            disabled={dockState === "transcribing" || dockState === "processing"}
            aria-label="Start voice recording"
          >
            <Mic size={17} /> Speak
          </button>
        )}

        <input
          id="voice-transcript-input"
          type="text"
          value={transcript}
          onChange={(e) => {
            setTranscript(e.target.value);
            if (inputSource !== "manual") setInputSource("manual");
          }}
          placeholder="Speak, review transcript, or type/dictate with Wispr Flow (e.g. 'What remains pending?')"
          aria-label="Transcript review and manual input"
        />

        <button
          type="submit"
          className="send-btn"
          disabled={!transcript.trim() || dockState === "processing" || dockState === "transcribing"}
          aria-label="Send message"
        >
          <Send size={16} /> Send
        </button>
      </form>
    </section>
  );
}
