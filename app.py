"""Plain tables comparing 12 original projects with reviewed aggregator records."""
import csv
import io
import json
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="Data center project updates", layout="wide")
st.markdown("""<style>
.block-container {max-width:1600px;padding-top:1.5rem;}
h1 {font-size:25px !important;font-weight:600 !important;}
h2 {font-size:19px !important;font-weight:600 !important;margin-top:1.8rem;}
.sheet-wrap {overflow-x:auto;}
.sheet {border-collapse:collapse;width:100%;font-family:Arial,sans-serif;
font-size:13px;color:#111;background:white;table-layout:fixed;min-width:950px;}
.sheet th,.sheet td {border:1px solid #ccc;padding:8px 10px;text-align:left;
vertical-align:top;line-height:1.45;overflow-wrap:anywhere;}
.sheet th {background:#f0f0f0;font-weight:600;}
.sheet a {color:#1756a9;text-decoration:underline;}
.sheet .muted {color:#666;}
.sheet .entry + .entry {margin-top:8px;}
</style>""", unsafe_allow_html=True)


def text(value):
    return escape(str(value))


def link(url, label):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in {"savrn.com", "groundtrace.io", "www.eia.gov"}:
        return ""
    return f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{text(label)}</a>'


def table(headers, widths, rows):
    columns = "".join(f'<col style="width:{w}%">' for w in widths)
    heading = "".join(f"<th>{text(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    st.markdown(f'<div class="sheet-wrap"><table class="sheet"><colgroup>{columns}</colgroup>'
                f'<thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table></div>', unsafe_allow_html=True)


def entries(values):
    return "".join(f'<div class="entry">{value}</div>' for value in values)


def csv_bytes(rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        # CSV exports should not turn a provider's text into spreadsheet formulas.
        writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for k, v in row.items()})
    return buffer.getvalue().encode("utf-8-sig")


def eia_description(plants):
    labels = {"OP": "operating", "P": "planned; approvals not initiated",
              "L": "approvals pending", "T": "approved; construction not started",
              "U": "under construction (up to 50%)", "V": "under construction (over 50%)"}
    descriptions = []
    for plant in plants:
        changes = []
        for change in plant.get("planned_date_changes", []):
            changes.append(f"{change['units']} {plant['fuel_name'].lower()} generators ({change['capacity_mw']:,.0f} MW): "
                           f"planned operation {change['before']} → {change['after']}.")
        parts = []
        for status, mw in plant["stages"].items():
            code = status.split(")", 1)[0].lstrip("(")
            stage = labels.get(code, status)
            # Point Beach is an existing grid plant: its total MW are not the campus's allocation.
            parts.append(stage if plant["plant_id"] == 4046 else f"{mw:,.1f} MW {stage}")
        description = " ".join(changes) + (" " if changes else "") + f"{plant['fuel_name']}: " + "; ".join(parts) + "."
        if plant["changed_generators"] == 0:
            description += " No change in these generator records since August."
        elif not changes:
            description += f" {plant['changed_generators']} generator records changed since August."
        descriptions.append(description)
    return descriptions


try:
    projects = pd.read_csv(ROOT / "projects.csv", dtype=str).fillna("").to_dict("records")
    data = json.loads((ROOT / "demo_data.json").read_text())
    ids = {p["project_id"] for p in projects}
    if len(projects) != 12 or len(ids) != 12 or data.get("schema_version") != 2:
        raise ValueError("Expected the original 12 projects and the version 2 snapshot")
    for record in data["updates"] + data["power"]:
        if record["project_id"] not in ids or not link(record["source_url"], record["provider"]):
            raise ValueError("Invalid project or source in snapshot")
    for record in data["updates"]:
        if not date(2026, 9, 1) <= date.fromisoformat(record["event_date"]) <= date.fromisoformat(data["checked_on"]):
            raise ValueError("Invalid event date")
except (OSError, KeyError, ValueError) as exc:
    st.error(f"Could not read the demo files: {exc}")
    st.stop()

st.title("Data center project updates")
st.caption(f"12 projects · Original snapshot: 12 Aug 2026 · Selected records since 1 Sep 2026 · Checked: {data['checked_on']}")
if data.get("issues"):
    st.warning("Some source records could not be verified during the last refresh. Affected entries are marked below.")

rows, export = [], []
for project in projects:
    pid = project["project_id"]
    records = [r for r in data["updates"] if r["project_id"] == pid]
    issue = any(r["project_id"] == pid and r["category"] == "updates" for r in data.get("issues", []))
    old = project["old_stage"] + " — " + project["old_latest_update"]
    dates = [r["event_date"] for r in records]
    summaries = [r["summary"] for r in records]
    sources = [link(r["source_url"], r["provider"]) for r in records]
    if issue:
        summaries.append("A selected record could not be reverified; check the source before using it.")
    if not records and not issue:
        summaries = ["No dated update verified in the selected sources."]
    rows.append([text(project["demo_name"]), text(old), entries(map(text, dates)) or "—",
                 entries(map(text, summaries)), entries(sources) or "—"])
    export.append({"project_id": pid, "project": project["demo_name"], "august_record": old,
                   "event_dates": " | ".join(dates), "recorded_developments": " | ".join(summaries),
                   "providers": " | ".join(r["provider"] for r in records),
                   "sources": " | ".join(r["source_url"] for r in records)})

table(["Project", "August record", "Event date", "Recorded development", "Source"], [17, 25, 9, 40, 9], rows)
st.caption("No update found does not necessarily mean no change occurred.")
st.download_button("Download project CSV", csv_bytes(export), "project_comparison.csv", "text/csv")

st.subheader("Power records")
eia = data.get("eia", {})
period = eia.get("period", "unavailable")
st.caption(f"Reported arrangements from SAVRN; generator inventory from EIA ({period}).")
rows, power_export = [], []
for project in projects:
    pid = project["project_id"]
    records = [r for r in data["power"] if r["project_id"] == pid]
    plants = [p for p in eia.get("plants", []) if p["project_id"] == pid]
    arrangement = " ".join(r["summary"] for r in records) or "Not established in selected sources."
    descriptions = eia_description(plants)
    eia_text = " ".join(descriptions) or ("EIA refresh unavailable." if eia.get("error") else "No verified plant match in this demo.")
    sources = [link(r["source_url"], r["provider"]) for r in records]
    if plants:
        sources.append(link(eia["source_url"], "EIA inventory"))
    rows.append([text(project["demo_name"]), text(arrangement), entries(map(text, descriptions)) if descriptions else text(eia_text), entries(sources) or "—"])
    power_export.append({"project_id": pid, "project": project["demo_name"], "reported_power": arrangement,
                         "eia_period": period, "eia_record": eia_text,
                         "eia_plant_ids": " | ".join(str(p["plant_id"]) for p in plants),
                         "sources": " | ".join([r["source_url"] for r in records] + ([eia["source_url"]] if plants else []))})
table(["Project", "Reported power arrangement", f"August → {period} (EIA)", "Source"], [17, 37, 37, 9], rows)
st.download_button("Download power CSV", csv_bytes(power_export), "project_power.csv", "text/csv")
st.caption("Sources: SAVRN (CC BY 4.0), Groundtrace public project records, U.S. EIA.")
