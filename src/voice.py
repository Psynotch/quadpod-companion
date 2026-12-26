"""Friendly Gemini-powered voice assistant with mic STT, wake word, and TTS."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from typing import Sequence

from src.config import RobotConfig, VoiceConfig

logger = logging.getLogger(__name__)

VALID_ACTIONS = (
    "none",
    "stand",
    "sit",
    "walk_forward",
    "walk_backward",
    "turn_left",
    "turn_right",
    "wave",
    "shake",
    "wiggle",
    "dance",
)

SYSTEM_INSTRUCTIONS_TEMPLATE = """{personality}

You also control your quadruped spider robot body!
Always respond ONLY with valid JSON matching this exact schema:
{{
  "reply": "<short, friendly spoken sentence>",
  "action": "<one of: none, stand, sit, walk_forward, walk_backward, turn_left, turn_right, wave, shake, wiggle, dance>"
}}

Guidelines:
- Choose an action only when the user asks you to move/pose or when a friendly gesture (wave/shake/wiggle/dance) fits naturally.
- Keep "reply" concise and conversational (1-3 sentences, no markdown or emojis).
"""


@dataclass(frozen=True)
class RobotResponse:
    """Structured response from the AI brain."""

    reply: str
    action: str = "none"


def extract_wake_command(text: str, wake_words: Sequence[str], require_wake_word: bool) -> str | None:
    """Strip wake word if present; return None if wake word is required and absent."""
    cleaned = text.strip()
    if not cleaned:
        return None
    if not require_wake_word:
        return cleaned

    lower = cleaned.lower()
    for wake in sorted(wake_words, key=len, reverse=True):
        w = wake.lower().strip()
        if lower == w:
            return "hello"
        if lower.startswith(w + " ") or lower.startswith(w + ","):
            remainder = cleaned[len(w) :].lstrip(" ,:!?").strip()
            return remainder or "hello"
    return None


def parse_llm_response(raw_text: str) -> RobotResponse:
    """Parse structured JSON {reply, action} from Gemini, with plain-text fallback."""
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()

    try:
        payload = json.loads(cleaned)
        if isinstance(payload, dict):
            reply = str(payload.get("reply", "")).strip() or "I heard you!"
            action = str(payload.get("action", "none")).strip().lower()
            if action not in VALID_ACTIONS:
                action = "none"
            return RobotResponse(reply=reply, action=action)
    except json.JSONDecodeError:
        pass

    return RobotResponse(reply=raw_text.strip() or "I'm listening!", action="none")


class FallbackBrain:
    """Offline rule-based friendly brain used when GEMINI_API_KEY is absent."""

    def __init__(self, robot_name: str = "Buddy") -> None:
        self.robot_name = robot_name

    def respond(self, user_text: str, visible_person: str | None = None) -> RobotResponse:
        q = user_text.lower()
        who = f" {visible_person}" if visible_person and visible_person != "Unknown" else ""

        if "shake" in q:
            return RobotResponse(f"Nice to meet you{who}! Shake my paw!", "shake")
        if any(k in q for k in ("wave", "hello", "hi", "hey")):
            return RobotResponse(f"Hey{who}! It's great to hang out with you!", "wave")
        if "sit" in q:
            return RobotResponse("Sure thing, taking a comfy seat!", "sit")
        if "stand" in q or "up" in q:
            return RobotResponse("Standing tall and ready to go!", "stand")
        if "forward" in q or "come" in q:
            return RobotResponse("On my way forward!", "walk_forward")
        if "back" in q:
            return RobotResponse("Stepping back carefully!", "walk_backward")
        if "left" in q:
            return RobotResponse("Turning left!", "turn_left")
        if "right" in q:
            return RobotResponse("Turning right!", "turn_right")
        if "dance" in q:
            return RobotResponse("Watch my spider dance moves!", "dance")
        if any(k in q for k in ("wiggle", "happy")):
            return RobotResponse("Here is my happy spider wiggle!", "wiggle")

        return RobotResponse(
            f"I'm {self.robot_name}! Set GEMINI_API_KEY so we can have full AI chats, "
            "or ask me to walk, turn, sit, stand, wave, or wiggle!",
            "none",
        )


class GeminiBrain:
    """Conversational AI brain using the Google GenAI SDK."""

    def __init__(self, robot_cfg: RobotConfig, voice_cfg: VoiceConfig) -> None:
        from google import genai  # type: ignore import-not-found
        from google.genai import types  # type: ignore import-not-found

        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise EnvironmentError("GEMINI_API_KEY environment variable is not set.")

        self._client = genai.Client(api_key=api_key)
        self._types = types
        self._model = voice_cfg.gemini_model
        self._system_prompt = SYSTEM_INSTRUCTIONS_TEMPLATE.format(
            personality=robot_cfg.personality.strip()
        )
        self._history: list[dict[str, str]] = []

    def respond(self, user_text: str, visible_person: str | None = None) -> RobotResponse:
        context_prefix = ""
        if visible_person and visible_person != "Unknown":
            context_prefix = f"[Camera sees: {visible_person}] "
        elif visible_person == "Unknown":
            context_prefix = "[Camera sees an unfamiliar person] "

        prompt = f"{context_prefix}User: {user_text}"
        recent = "\n".join(
            f"{m['role']}: {m['text']}" for m in self._history[-6:]
        )
        full_prompt = f"{recent}\n{prompt}".strip() if recent else prompt

        response = self._client.models.generate_content(
            model=self._model,
            contents=full_prompt,
            config=self._types.GenerateContentConfig(
                system_instruction=self._system_prompt,
                response_mime_type="application/json",
                temperature=0.7,
            ),
        )
        raw = response.text or ""
        parsed = parse_llm_response(raw)

        self._history.append({"role": "User", "text": user_text})
        self._history.append({"role": "Buddy", "text": parsed.reply})
        return parsed


def create_brain(robot_cfg: RobotConfig, voice_cfg: VoiceConfig) -> GeminiBrain | FallbackBrain:
    """Create GeminiBrain if configured, otherwise fall back gracefully."""
    try:
        brain = GeminiBrain(robot_cfg, voice_cfg)
        logger.info("Voice brain initialized with Gemini (%s).", voice_cfg.gemini_model)
        return brain
    except Exception as exc:
        logger.warning("Using offline FallbackBrain (%s).", exc)
        return FallbackBrain(robot_cfg.name)


class SpeechIO:
    """Handles microphone listening (STT) and spoken output (TTS) with text fallback."""

    def __init__(self, cfg: VoiceConfig, force_text: bool = False) -> None:
        self.cfg = cfg
        self.force_text = force_text
        self._recognizer = None
        self._mic = None
        self._tts = None
        self._speak_lock = threading.Lock()

        if not force_text and cfg.stt_backend in ("auto", "google"):
            try:
                import speech_recognition as sr  # type: ignore import-not-found

                self._sr = sr
                self._recognizer = sr.Recognizer()
                self._mic = sr.Microphone()
                with self._mic as source:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.5)
                logger.info("Microphone STT ready.")
            except Exception as exc:
                logger.warning("Microphone STT unavailable (%s). Use --text mode for typing.", exc)
                self._recognizer = None
                self._mic = None

        if cfg.tts_backend in ("auto", "pyttsx3"):
            try:
                import pyttsx3  # type: ignore import-not-found

                self._tts = pyttsx3.init()
                self._tts.setProperty("rate", 165)
                logger.info("Offline pyttsx3 TTS ready.")
            except Exception as exc:
                logger.warning("pyttsx3 TTS unavailable (%s); falling back to console/gTTS.", exc)

    def listen_command(self) -> str | None:
        """Listen from mic (or prompt in text mode) and apply wake-word filtering."""
        if self.force_text or self._recognizer is None or self._mic is None:
            try:
                raw = input("You> ").strip()
            except EOFError:
                return None
            # In text mode, allow direct chatting without typing wake word
            return raw or None

        try:
            with self._mic as source:
                audio = self._recognizer.listen(
                    source,
                    timeout=self.cfg.listen_timeout_sec,
                    phrase_time_limit=self.cfg.phrase_time_limit_sec,
                )
            transcript = self._recognizer.recognize_google(audio)
            logger.info("Heard: %s", transcript)
            return extract_wake_command(
                transcript,
                self.cfg.wake_words,
                self.cfg.require_wake_word,
            )
        except self._sr.WaitTimeoutError:
            return None
        except self._sr.UnknownValueError:
            return None
        except Exception as exc:
            logger.debug("STT error: %s", exc)
            return None

    def speak(self, text: str) -> None:
        """Speak text aloud via pyttsx3/gTTS and print to console."""
        # pyttsx3 and audio playback backends are not thread-safe. Face
        # recognition and the voice worker can both request speech.
        with self._speak_lock:
            print(f"Buddy> {text}")
            if self._tts is not None:
                try:
                    self._tts.say(text)
                    self._tts.runAndWait()
                    return
                except Exception as exc:
                    logger.debug("pyttsx3 speak failed: %s", exc)

            if self.cfg.tts_backend == "gtts":
                try:
                    from gtts import gTTS  # type: ignore import-not-found

                    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=True) as tmp:
                        gTTS(text=text, lang="en").save(tmp.name)
                        os.system(f"mpg123 -q {tmp.name}")
                except Exception as exc:
                    logger.debug("gTTS speak failed: %s", exc)
