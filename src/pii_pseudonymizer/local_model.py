"""Which detection model the app uses: the folder of PII_MODEL_DIR, or the approved model of a
channel (PII_MODEL_CHANNEL) installed by model_delivery.py. Loads it when the app starts.
"""

import os
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from time import perf_counter

from pii_pseudonymizer import client, engine
from pii_pseudonymizer.model_delivery import (
    CHANNEL_MODELS,
    InstalledModel,
    InstallError,
    InstallProgress,
    InstallTracker,
    ModelStore,
)
from pii_pseudonymizer.spans import Span

Detect = Callable[[str], list[Span]]


@dataclass(frozen=True)
class DetectionModel:
    detect: Detect | None
    label: str
    record: InstalledModel | None = None


class NotReady(Exception):
    """No model can serve a message now. Its message is the sentence for the user."""


def local_install_time(installed_at: str) -> str:
    return datetime.fromisoformat(installed_at).astimezone().strftime("%d %b %Y at %H:%M %Z")


# How the card names the models that operating_points recognises from their files.
MODEL_NAMES = {
    "student-distilled-int8": "student (distilled, int8)",
    "student-control-int8": "student (control, int8)",
    "v2-aug-run2-e1": "teacher v2",
    "teacher-v1": "teacher v1",
    "teacher-v1-epoch-1": "teacher v1, epoch 1",
}


def model_name(detector) -> str:
    """The card's name for a loaded manual model: ours by name, any other by its folder."""
    name = getattr(getattr(detector, "operating_point", None), "name", None)
    return MODEL_NAMES.get(name, name) or f"{engine.MODEL} (unrecognized)"


class LocalModel:
    def __init__(self, channel: str | None = None):
        self.channel = channel
        self.store = ModelStore(channel) if channel in CHANNEL_MODELS else None
        self._busy = threading.Lock()  # one load or install at a time
        self._loading_since: float | None = None
        self._install: InstallTracker | None = None
        self.load_seconds: float | None = None
        self.load_error: str | None = None
        self.model_name: str | None = None  # manual mode, once the model has loaded
        # The result of the last install: (changed, failure), as the old page kept it.
        self.last_install: tuple[bool | None, str | None] = (None, None)

    @classmethod
    def from_environment(cls) -> "LocalModel":
        return cls(os.environ.get("PII_MODEL_CHANNEL"))

    @property
    def mode(self) -> str:
        if self.channel is None:
            return "manual"
        return self.channel if self.store is not None else "invalid"

    # Loading at start

    def start(self) -> threading.Thread:
        """Load the model in a thread, so the page can show it loading."""
        self._loading_since = perf_counter()
        thread = threading.Thread(target=self._load, name="model-load", daemon=True)
        thread.start()
        return thread

    def _load(self) -> None:
        with self._busy:
            started = self._loading_since or perf_counter()
            try:
                if self.mode == "manual":
                    self.model_name = model_name(engine._model())
                elif self.store is not None:
                    self._active()
            except Exception as error:  # The model's libraries raise their own errors.
                self.load_error = f"{type(error).__name__}: {error}"
            finally:
                self.load_seconds = perf_counter() - started
                self._loading_since = None

    @property
    def loading(self) -> bool:
        return self._loading_since is not None

    # Channel mode: the newest installed version that loads

    def _active(self):
        """Return (history, active record, detect). Raises OSError or sqlite3.Error."""
        history = self.store.installed()
        for record in history:
            try:
                detect = engine.load_installed_model(self.store.path(record)).detect
            except Exception:  # A missing or broken checkpoint cannot serve prompts.
                continue
            return history, record, detect
        return history, None, None

    def install(self) -> dict:
        """Install the latest approved model of the channel and return the new status."""
        if self.store is None:
            raise NotReady("This app uses the model folder of PII_MODEL_DIR.")
        if not self._busy.acquire(blocking=False):
            raise NotReady("The model is busy loading or installing. Try again in a moment.")
        self._install = tracker = InstallTracker()
        try:
            try:
                changed = self.store.update(engine.load_installed_model, progress=tracker)
                self.last_install = (changed, None)
            except InstallError as error:
                self.last_install = (None, str(error))
            except Exception:
                # A library error may contain delivery credentials or a local file path.
                self.last_install = (None, "The approved model could not be installed")
            status = self.status()
            if self.last_install[1] is not None:
                tracker.record(running=False, failed=True, seconds_left=None)
            elif tracker.snapshot.phase == "offer":
                self._install = None  # The approved model was already installed.
            elif not status["can_send"] or status["version"] != status["history"][0]["version"]:
                tracker.record(running=False, failed=True)
            else:
                tracker.record(phase="installed", running=False)
            return {**status, "installing": False, "install_progress": self.install_progress()}
        finally:
            self._busy.release()

    def install_progress(self) -> InstallProgress | None:
        tracker = self._install
        return tracker.snapshot if tracker is not None else None

    # What the page shows and what a message uses

    def detector(self) -> DetectionModel:
        """Pin the detector and its identity for a message."""
        status, model = self._resolve()
        if model is None:
            raise NotReady(status["message"])
        return model

    def status(self) -> dict:
        status, _ = self._resolve()
        return status

    def _resolve(self) -> tuple[dict, DetectionModel | None]:
        progress = self.install_progress()
        base = {
            "mode": self.mode,
            "backend": client.BACKEND_URL,
            "load_seconds": self.load_seconds,
            "elapsed_seconds": None,
            "action": None,
            "history": [],
            "installing": progress is not None and progress.running,
            "install_progress": progress,
        }
        if self.mode == "invalid":
            return {
                **base,
                "state": "failed",
                "version": "no model",
                "caption": "",
                "message": "Set PII_MODEL_CHANNEL to release or demo and restart the app.",
                "tone": "error",
                "can_send": False,
            }, None
        if self.loading:
            return {
                **base,
                "state": "loading",
                "version": "",
                "caption": "",
                "message": "Loading the detection model on this laptop.",
                "tone": "info",
                "elapsed_seconds": round(perf_counter() - self._loading_since, 1),
                "can_send": False,
            }, None
        if self.mode == "manual":
            status = self._manual_status(base)
            model = DetectionModel(None, status["version"]) if status["can_send"] else None
            return status, model
        return self._channel_status(base)

    def _manual_status(self, base: dict) -> dict:
        name = self.model_name or engine.MODEL
        caption = (
            f"Personal data is found on this device, with the model {name}. "
            f"Only the pseudonymized content goes to the backend ({client.BACKEND_URL})."
        )
        if self.load_error:
            return {
                **base,
                "state": "failed",
                "version": name,
                "caption": caption,
                "message": f"The local model could not load: {self.load_error}. Check that "
                "PII_MODEL_DIR is the folder of the detection model (README), then restart.",
                "tone": "error",
                "can_send": False,
            }
        return {
            **base,
            "state": "ready",
            "version": name,
            "caption": caption,
            "message": "Model ready.",
            "tone": "info",
            "can_send": True,
        }

    def _channel_status(self, base: dict) -> tuple[dict, DetectionModel | None]:
        channel = self.channel
        try:
            history, active, detect = self._active()
        except (OSError, sqlite3.Error):
            return {
                **base,
                "state": "failed",
                "version": "no model",
                "caption": "",
                "message": "The app could not read its installed models.",
                "tone": "error",
                "can_send": False,
            }, None
        button = (
            "Install any available model update"
            if detect is not None
            else "Install latest approved detection model"
        )
        name = CHANNEL_MODELS[channel]
        changed, failure = self.last_install
        status = {
            **base,
            "action": button,
            "history": [
                {
                    "version": f"{name} v{record.version}",
                    "installed": local_install_time(record.installed_at),
                    "sha256": record.sha256,
                    "gate_run": record.gate_run_id,
                }
                for record in history
            ],
            "tone": "info",
            "caption": "",
        }
        if active is not None:
            label = f"{name} v{active.version}"
            status.update(
                state="ready",
                version=label,
                sha256=active.sha256,
                caption=f"Using {label}, installed {local_install_time(active.installed_at)}.",
                message="Model ready.",
                can_send=True,
            )
            if failure:
                status.update(message=f"{failure}, so the app is still using {label}.")
                status["tone"] = "warning"
            elif active != history[0]:
                status.update(
                    message=f"Model v{history[0].version} is unavailable, "
                    f"so the app is using {label}.",
                    tone="warning",
                )
            elif changed is not None:
                status.update(
                    message=f"Installed {label}. Enter a prompt or attach files to try it."
                    if changed
                    else f"{label} is already installed.",
                    tone="success",
                )
            return status, DetectionModel(detect, label, active)
        status.update(state="needs-install", version="no model", can_send=False)
        if failure:
            status.update(
                message=f"{failure}, so retry with {button} to get the approved model you "
                "need before sending.",
                tone="warning",
            )
        elif history:
            status.update(
                message=f"Click {button} to install a working model before sending.",
                tone="warning",
            )
        else:
            status["message"] = (
                f"The latest approved {channel} model will find personal details in your prompts "
                "or attached files. It needs to be downloaded first."
            )
        return status, None
