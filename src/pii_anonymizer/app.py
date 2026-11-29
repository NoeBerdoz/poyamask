"""Local user interface. Start it with: uv run python -m pii_anonymizer"""

import os
import sqlite3
from collections.abc import Callable
from datetime import datetime
from time import perf_counter, sleep
from uuid import uuid4

import sentry_sdk
import streamlit as st

from pii_anonymizer.client import BACKEND_URL, ask_backend
from pii_anonymizer.engine import (
    MODEL,
    load_installed_model,
    pseudonymize,
    restore,
    use_installed_model,
)
from pii_anonymizer.feedback import save_feedback
from pii_anonymizer.files import FILE_TYPES, read_text
from pii_anonymizer.model_delivery import CHANNEL_MODELS, InstallError, ModelStore
from pii_anonymizer.monitoring import injected_slowdown
from pii_anonymizer.spans import Span


def rate(result: dict) -> None:
    stars = st.session_state[result["id"]]
    if stars is not None:  # None when the user removes the rating
        save_feedback(
            result["id"],
            stars + 1,
            result["pseudonymization_seconds"],
            result["response_seconds"],
            model=result.get("model", MODEL),
        )


def local_install_time(installed_at: str) -> str:
    return datetime.fromisoformat(installed_at).astimezone().strftime("%d %b %Y at %H:%M %Z")


def installed_model(store: ModelStore) -> tuple[Callable[[str], list[Span]] | None, str]:
    try:
        history = store.installed()
    except (OSError, sqlite3.Error):
        st.error("The app could not read its installed models.")
        return None, "no model"
    active = None
    detect = None
    for record in history:
        try:
            detect = load_installed_model(store.path(record)).detect
        except Exception:  # A missing or broken checkpoint cannot serve prompts.
            continue
        active = record
        break

    status_key = f"{store.channel}_model_update"
    button = (
        "Install any available model update"
        if detect is not None
        else "Install latest approved detection model"
    )
    if st.button(button):
        try:
            with st.spinner("Checking for and installing the latest approved model..."):
                st.session_state[status_key] = (store.update(load_installed_model), None)
        except InstallError as error:
            st.session_state[status_key] = (None, str(error))
        st.rerun()

    name = CHANNEL_MODELS[store.channel]
    changed, failure = st.session_state.get(status_key, (None, None))
    if active is not None:
        label = f"{name} v{active.version}"
        st.caption(f"Using {label}, installed {local_install_time(active.installed_at)}.")
        if failure:
            st.warning(f"{failure}, so the app is still using {label}.")
        elif active != history[0]:
            st.warning(f"Model v{history[0].version} is unavailable, so the app is using {label}.")
        elif changed is not None:
            st.success(
                f"Installed {label}. Enter a prompt or attach files to try it."
                if changed
                else f"{label} is already installed."
            )
    else:
        label = "no model"
        if failure:
            st.warning(
                f"{failure}, so retry with **{button}** to get the approved model you need "
                "before sending."
            )
        elif history:
            st.warning(f"Click **{button}** to install a working model before sending.")
        else:
            st.caption(
                f"The latest approved {store.channel} model will find personal details "
                "on this device."
            )

    if history:
        with st.expander(
            "Installed models", key=f"{store.channel}_model_history", on_change="rerun"
        ):
            st.dataframe(
                [
                    {
                        "Version": f"{name} v{record.version}",
                        "Installed (local time)": local_install_time(record.installed_at),
                        "Archive SHA-256": record.sha256,
                        "Gate run": record.gate_run_id,
                    }
                    for record in history
                ],
                hide_index=True,
                column_config={
                    "Archive SHA-256": st.column_config.TextColumn(
                        help="The archive fingerprint matched to the model's approval record."
                    ),
                    "Gate run": st.column_config.TextColumn(
                        help="The ID of the model's approval record in MLflow."
                    ),
                },
            )
    return detect, label


st.set_page_config(page_title="PII anonymizer")
st.title("PII anonymizer")
channel = os.environ.get("PII_MODEL_CHANNEL")
detect, model_label = None, MODEL
if channel is None:
    st.caption(
        f"Personal data is found on this device, with the model {MODEL}. "
        f"Only the pseudonymized content goes to the backend ({BACKEND_URL})."
    )
    prompt = st.text_area("Prompt", height=200)
    uploads = st.file_uploader("Files", type=FILE_TYPES, accept_multiple_files=True)
    submit = st.button("Pseudonymize and answer", type="primary")
elif channel in CHANNEL_MODELS:
    st.caption(
        "The app replaces personal details with placeholders on this device, then sends the "
        "edited text for an answer."
    )
    detect, model_label = installed_model(ModelStore(channel))
    prompt = st.text_area(
        "Prompt",
        height=200,
        help="Enter a prompt, attach files, or both. Use the answer button to send.",
    )
    uploads = st.file_uploader("Files (optional)", type=FILE_TYPES, accept_multiple_files=True)
    submit = st.button(
        "Replace personal details and answer", type="primary", disabled=detect is None
    )
else:
    st.error("Set PII_MODEL_CHANNEL to release or demo and restart the app.")
    st.stop()

if submit:
    st.session_state.pop("result", None)
    named_texts = [("Prompt", prompt)] if prompt.strip() else []
    for upload in uploads:
        try:
            text = read_text(upload.name, upload.getvalue())
        except Exception as error:  # each file library raises its own errors
            sentry_sdk.capture_exception(error)
            st.error(f"Could not read {upload.name}: {error}")
            st.stop()
        if not text.strip():
            # Sending the request without this file would answer a different question.
            st.error(
                f"No text found in {upload.name}, so nothing was sent. Scanned documents "
                "are not supported: remove the file or attach its text."
            )
            st.stop()
        named_texts.append((upload.name, text))

    if not named_texts:
        st.warning("Write a prompt or attach a file first.")
        st.stop()

    try:
        start = perf_counter()
        with st.spinner("Looking for personal data..."), use_installed_model(detect):
            if slowdown := injected_slowdown():
                sleep(slowdown)
            texts, mapping = pseudonymize([text for _, text in named_texts])
        pseudonymized = perf_counter()
    except Exception as error:  # the model's libraries raise their own errors
        sentry_sdk.capture_exception(error)
        # Regex results alone would look complete, so nothing is shown and nothing is sent.
        if channel is None:
            st.error(
                f"The local model could not finish, so nothing was sent: {error}\n\n"
                "Check that PII_MODEL_DIR is the folder of the detection model (README)."
            )
        else:
            st.error("The local model could not finish, so nothing was sent.")
        st.stop()
    sentry_sdk.metrics.distribution(
        "pseudonymization_time", (pseudonymized - start) * 1000, "millisecond"
    )

    try:
        with st.spinner("Waiting for the response..."):
            # Only the texts: a file name can contain personal data too.
            response = ask_backend("\n\n".join(texts))
    except OSError as error:
        sentry_sdk.capture_exception(error)
        st.error(
            f"The backend could not answer: {error}\n\n"
            "Check that it is running (`uv run python -m pii_anonymizer.backend`) and that "
            "PII_BACKEND_TOKEN is the same on both sides."
        )
        st.stop()
    restored, unknown = restore(response, mapping, texts)
    sentry_sdk.metrics.distribution(
        "full_response_time", (perf_counter() - start) * 1000, "millisecond"
    )

    # Clicking a star reruns this page, so the result must outlive the click on the button.
    st.session_state["result"] = {
        "id": str(uuid4()),
        "model": model_label,
        "names": [name for name, _ in named_texts],
        "texts": texts,
        "mapping": mapping,
        "response": restored,
        "unknown": unknown,
        "pseudonymization_seconds": pseudonymized - start,
        "response_seconds": perf_counter() - pseudonymized,
    }

if result := st.session_state.get("result"):
    if channel is None:
        st.subheader("Pseudonymized content")
        st.caption("Privacy boundary: only this content may leave the device.")
    else:
        st.subheader("Edited text sent for an answer")
    for name, text in zip(result["names"], result["texts"], strict=True):
        st.text(name)
        st.code(text, language=None, wrap_lines=True)

    st.subheader("Response")
    if channel is not None:
        st.caption("The app restores the original details in the answer on this device.")
    st.caption(
        f"Response time: {result['response_seconds']:.1f} s. "
        f"Pseudonymization: {result['pseudonymization_seconds']:.1f} s."
    )
    if result["unknown"]:
        st.warning(
            "The response contains placeholders that were never sent or that the model "
            "changed. "
            "They are shown as they are: " + ", ".join(f"`{token}`" for token in result["unknown"])
        )
    # Plain text: Markdown loads images by itself, so a response that ends with
    # ![](https://example.com/x.png?q=<PERSON_1>) would send the restored name without a click.
    st.code(result["response"], language=None, wrap_lines=True)
    st.feedback("stars", key=result["id"], on_change=rate, args=(result,))

    st.subheader("Mapping table")
    st.caption("Stays on this device.")
    if result["mapping"]:
        rows = [
            {"Placeholder": key, "Real value": value} for key, value in result["mapping"].items()
        ]
        st.dataframe(rows, hide_index=True)
    else:
        st.info("No personal data found.")
