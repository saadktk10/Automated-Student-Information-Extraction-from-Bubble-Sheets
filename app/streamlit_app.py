"""Review app (docs/UI.md): Extract, Review queue, Records. Calls only ExtractionService (rule 20).

Run: make app   (or: uv run streamlit run app/streamlit_app.py --server.address localhost)
Everything stays on this computer: the server listens on localhost only.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import streamlit as st

from bubblesheet.config import REPO_ROOT
from bubblesheet.models import FieldStatus
from bubblesheet.service import ExtractionService

STATUS_TEXT = {
    "review_not_required": ("green", "Review not required"),
    "review_required": ("orange", "Needs review"),
    "reviewed": ("blue", "Reviewed"),
    "failed": ("red", "Could not be processed"),
}
FIELD_TEXT = {
    "ok": ("green", "Read"),
    "empty": ("gray", "Left blank"),
    "absent": ("gray", "Not on this form"),
    "unreadable": ("orange", "Could not be read"),
    "ambiguous": ("orange", "Unclear"),
}


@st.cache_resource
def get_service() -> ExtractionService:
    """One service per app process, so the OCR models load once."""
    return ExtractionService()


def status_badge(status: str) -> str:
    colour, text = STATUS_TEXT.get(status, ("gray", status))
    return f":{colour}[**{text}**]"


def field_badge(status: str) -> str:
    colour, text = FIELD_TEXT.get(status, ("gray", status))
    return f":{colour}[{text}]"


def label(name: str) -> str:
    return name.replace("_", " ").capitalize()


def md(text: str) -> str:
    """Text from outside (file names) shown as plain text, never as Markdown links or formatting."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~])", r"\\\1", text)


def safe_name(name: str) -> str:
    """A plain file name: no folders, no odd characters."""
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name).name)
    return stem[:100] or "upload"


# ---------- Extract ----------


def page_extract(service: ExtractionService) -> None:
    st.header("Extract")
    uploads = st.file_uploader(
        "Upload sheets (JPG, PNG, TIFF or PDF)",
        type=["jpg", "jpeg", "png", "tif", "tiff", "pdf"],
        accept_multiple_files=True,
    )
    if not uploads:
        st.info("Drop one or more scanned or photographed sheets here, then press Process.")
        return
    if not st.button("Process", type="primary"):
        return
    progress = st.progress(0.0, text="Starting")
    outputs = []
    with tempfile.TemporaryDirectory(prefix="bubblesheet_") as tmp:  # the store keeps its own copy
        for done, upload in enumerate(uploads, start=1):
            path = Path(tmp) / f"{done:03d}" / safe_name(upload.name)  # own folder: same names never clash
            path.parent.mkdir()
            path.write_bytes(upload.getvalue())
            outputs += service.process_image(path)
            progress.progress(done / len(uploads), text=f"{done} of {len(uploads)} done")
    service.flag_duplicate_rolls([o.record.sheet_id for o in outputs])
    counts = {s: 0 for s in STATUS_TEXT}
    for o in outputs:
        counts[service.get_record(o.record.sheet_id).status.value] += 1
    st.write(
        f"{counts['review_not_required']} review not required · {counts['review_required']} need review · "
        f"{counts['failed']} could not be processed"
    )
    for output in outputs:
        show_record(service, output.record.sheet_id)


def show_record(service: ExtractionService, sheet_id: str) -> None:
    record = service.get_record(sheet_id)
    if record is None:
        return
    with st.container(border=True):
        st.subheader(md(record.source.filename))
        st.markdown(f"Status: {status_badge(record.status.value)}")
        for reason in record.review_reasons:
            st.markdown(f"- {reason}")
        left, right = st.columns(2)
        original, annotated = service.files.original(sheet_id), service.files.annotated(sheet_id)
        if original and original.suffix.lower() != ".pdf":
            left.image(str(original), caption="Original")
        if annotated:
            right.image(str(annotated), caption="Annotated")
        rows = [
            {"Field": label(n), "Value": f.value or "", "Status": FIELD_TEXT.get(f.status.value, ("", ""))[1]}
            for n, f in record.fields.items()
        ]
        st.table(rows)
        st.download_button(
            "Download JSON",
            record.model_dump_json(indent=2),
            file_name=f"{sheet_id}.json",
            mime="application/json",
            key=f"json-{sheet_id}",
        )


# ---------- Review queue ----------


def page_review(service: ExtractionService) -> None:
    st.header("Review queue")
    queue = service.list_review_queue()
    if not queue:
        st.success("Nothing to review.")
        return
    index = min(st.session_state.get("review_index", 0), len(queue) - 1)
    top = st.columns([3, 1, 1, 1])
    top[0].write(f"**{len(queue)} sheets need review**")
    if top[1].button("< Previous", disabled=index == 0):
        st.session_state.review_index = index - 1
        st.rerun()
    top[2].write(f"{index + 1} / {len(queue)}")
    if top[3].button("Next >", disabled=index >= len(queue) - 1):
        st.session_state.review_index = index + 1
        st.rerun()

    sheet_id = queue[index]["sheet_id"]
    record = service.get_record(sheet_id)
    st.subheader(md(record.source.filename))
    for reason in record.review_reasons:
        st.markdown(f"**Why:** {reason}")

    flagged = {
        n: f for n, f in record.fields.items() if f.status.value != "ok" and f.status.value != "absent"
    }
    fine = {n: f for n, f in record.fields.items() if n not in flagged}
    edits = {}
    for name, result in [*flagged.items(), *fine.items()]:
        expanded = name in flagged
        with st.expander(
            f"{label(name)} — {FIELD_TEXT.get(result.status.value, ('', ''))[1]}", expanded=expanded
        ):
            crop = service.files.path(result.crop_path)
            cols = st.columns([2, 3])
            if crop:
                cols[0].image(str(crop))
            key = f"{sheet_id}-{name}"
            if result.raw and result.raw != result.value:
                cols[1].write(f"Read as: `{result.raw}`")
            for suggestion in result.alternatives:
                if cols[1].button(f"Use {suggestion}", key=f"{key}-use-{suggestion}"):
                    st.session_state[f"{key}-value"] = suggestion  # only when the reviewer chooses it
            for issue in result.issues:
                cols[1].caption(issue)
            st.session_state.setdefault(f"{key}-value", result.value or "")
            value = cols[1].text_input(label(name), key=f"{key}-value").strip()
            choice = cols[1].radio("Status", list(CHOICES), horizontal=True, key=f"{key}-status")
            edit = decide_edit(result, value, choice)
            if edit is not None:
                edits[name] = edit

    st.divider()
    user = st.text_input("Your name (goes in the audit trail)", key="reviewer")
    pending = st.session_state.get("pending_problems", {}).get(sheet_id, {})
    confirm = False
    if pending:
        for name, reasons in pending.items():
            st.warning(f"{label(name)}: {' '.join(reasons)}")
        confirm = st.checkbox("Save these values anyway (real forms can contain odd values)", key="confirm")
    if st.button("Save and go to next", type="primary", disabled=not user.strip()):
        problems = {}
        for name, (value, status) in edits.items():
            found = service.apply_correction(sheet_id, name, value, status, user, confirm=confirm)
            if found:
                problems[name] = found
        if problems:  # show the reasons first, then ask (docs/UI.md)
            st.session_state.setdefault("pending_problems", {})[sheet_id] = problems
            st.rerun()
        st.session_state.get("pending_problems", {}).pop(sheet_id, None)
        service.finish_review(sheet_id, user)
        st.session_state.review_index = index
        st.rerun()


CHOICES = {
    "Keep as read": None,
    "Value as typed": FieldStatus.OK,
    "Left blank": FieldStatus.EMPTY,
    "Unreadable": FieldStatus.UNREADABLE,
}


def decide_edit(result, value: str, choice: str):
    """What the reviewer changed, as (value, status), or None when nothing changed.

    Typing a value, or choosing a suggestion, makes it the field's value. "Left blank" and
    "Unreadable" apply only when chosen. Nothing changes a field the reviewer did not touch."""
    status = CHOICES[choice]
    typed = value or None
    if status is None:  # keep as read, unless a new value was typed or a suggestion chosen
        if typed is not None and typed != result.value:
            return typed, FieldStatus.OK
        return None
    if status is FieldStatus.OK:
        if typed is None or (typed == result.value and result.status is FieldStatus.OK):
            return None
        return typed, FieldStatus.OK
    if status is result.status:
        return None
    return None, status


# ---------- Records ----------


def page_records(service: ExtractionService) -> None:
    st.header("Records")
    cols = st.columns([2, 2])
    search = cols[0].text_input("Search by name, roll number or file")
    labels = {"All": None, **{text: key for key, (_, text) in STATUS_TEXT.items()}}
    chosen = cols[1].selectbox("Status", list(labels))
    rows = service.list_records(labels[chosen], search or None)
    if not rows:
        st.info("No records yet. Process sheets on the Extract page.")
        return
    st.dataframe(
        [
            {
                "Sheet": r["sheet_id"],
                "File": r["filename"],
                "Status": STATUS_TEXT[r["status"]][1],
                "Processed": r["processed_at"],
            }
            for r in rows
        ],
        use_container_width=True,
        hide_index=True,
    )

    if st.button("Prepare exports (CSV, JSON, XLSX)"):
        with tempfile.TemporaryDirectory() as tmp:  # copies of student data are removed right away
            st.session_state.exports = {
                fmt: service.export(fmt, Path(tmp) / f"records.{fmt}").read_bytes()
                for fmt in ("csv", "json", "xlsx")
            }
    exports = st.session_state.get("exports")
    if exports:
        mimes = {
            "csv": "text/csv",
            "json": "application/json",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }
        for col, (fmt, data) in zip(st.columns(3), exports.items(), strict=True):
            col.download_button(f"Download {fmt.upper()}", data, file_name=f"records.{fmt}", mime=mimes[fmt])

    sheet_id = st.selectbox("Details for sheet", [r["sheet_id"] for r in rows])
    if sheet_id:
        show_record(service, sheet_id)
        history = service.corrections(sheet_id)
        st.write("**Correction history**" if history else "No corrections.")
        if history:
            st.table(
                [
                    {
                        "Field": h["field_name"],
                        "Old": h["old_value"] or h["old_status"],
                        "New": h["new_value"] or h["new_status"],
                        "By": h["corrected_by"],
                        "When": h["corrected_at"],
                        "Reason": h["reason"] or "",
                    }
                    for h in history
                ]
            )
        sure = st.checkbox("I want to delete this sheet, its images and its history", key=f"del-{sheet_id}")
        if st.button("Delete sheet", disabled=not sure):
            service.delete_sheet(sheet_id)
            st.success("Deleted.")
            st.rerun()


# ---------- Monitoring ----------


def page_monitoring(service: ExtractionService) -> None:
    st.header("Monitoring")
    numbers = service.stats()
    if not numbers["total"]:
        st.info("No sheets processed yet.")
        return
    cols = st.columns(4)
    cols[0].metric("Sheets", numbers["total"])
    cols[1].metric("Need review", f"{100 * numbers['review_rate']:.0f}%")
    cols[2].metric("Could not be processed", f"{100 * numbers['failure_rate']:.0f}%")
    if numbers["time_ms"]:
        cols[3].metric("Time per sheet (median)", f"{numbers['time_ms']['median'] / 1000:.1f} s")
    st.caption(
        "A sudden rise in review or failure rate usually means a new form, a scanner problem or poor photos."
    )
    st.subheader("Most common review reasons")
    st.table([{"Reason": reason, "Sheets": count} for reason, count in numbers["top_reasons"]])
    st.subheader("Sheets per day")
    st.bar_chart(numbers["per_day"])
    st.subheader("Improvement loop")
    st.write("Every correction beside the machine's reading, as a labelled set for later improvement.")
    if st.button("Prepare corrections export"):
        with tempfile.TemporaryDirectory() as tmp:
            st.session_state.corrections_csv = service.export_corrections(Path(tmp) / "c.csv").read_bytes()
    if st.session_state.get("corrections_csv"):
        st.download_button(
            "Download corrections CSV",
            st.session_state.corrections_csv,
            file_name="corrections.csv",
            mime="text/csv",
        )


def main() -> None:
    st.set_page_config(page_title="Bubble sheet extraction", layout="wide")
    service = get_service()
    page = st.sidebar.radio("Page", ["Extract", "Review queue", "Records", "Monitoring"])
    root = service.root.relative_to(REPO_ROOT) if service.root.is_relative_to(REPO_ROOT) else service.root
    st.sidebar.caption(f"Data folder: {root}")
    {
        "Extract": page_extract,
        "Review queue": page_review,
        "Records": page_records,
        "Monitoring": page_monitoring,
    }[page](service)


main()
