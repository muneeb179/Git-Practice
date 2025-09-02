#!/usr/bin/env python3
"""
Filter Google Takeout Location History (JSON) for a date range.

Supports BOTH formats:
1) Classic "Location History.json" with "locations": [...]
2) Semantic monthly JSON with "timelineObjects": [{"placeVisit": ...}, {"activitySegment": ...}]

Outputs (in --outdir):
- filtered_locations.csv
- filtered_locations.xlsx
- filtered_locations.kml      (simple placemarks you can open in Google Earth)

Example:
  python filter_location_history.py --input "/path/Location History.json" \
    --start 2024-07-01 --end 2024-07-30 --tz Asia/Karachi --outdir "/path/out"
"""
import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any

import pandas as pd


def to_utc_datetime_from_ms(ms_str: str) -> datetime:
    # Google stores timestampMs as milliseconds since epoch (UTC)
    ts = int(ms_str) / 1000.0
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def to_utc_datetime_from_rfc3339(ts_str: str) -> datetime:
    # e.g., "2024-07-03T11:43:12.123Z" or without millis
    # pandas is robust for parsing; ensure tz-aware in UTC
    return pd.to_datetime(ts_str, utc=True).to_pydatetime()


def parse_classic_locations(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Parse classic 'locations' format."""
    out = []
    locations = data.get("locations", [])
    for loc in locations:
        try:
            utc_dt = to_utc_datetime_from_ms(loc["timestampMs"])
            lat = loc.get("latitudeE7")
            lng = loc.get("longitudeE7")
            if lat is None or lng is None:
                continue
            lat = lat / 1e7
            lng = lng / 1e7
            acc = loc.get("accuracy")
            out.append({
                "utc_datetime": utc_dt,
                "latitude": lat,
                "longitude": lng,
                "accuracy_m": acc,
                "event": "rawPoint",
                "name": None,
                "address": None,
                "source": "classic",
            })
        except Exception:
            # skip malformed entries
            continue
    return out


def parse_semantic_timeline(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Parse semantic monthly 'timelineObjects' format into point-like rows.
    We create points for start/end of visits and segments.
    """
    out = []
    objs = data.get("timelineObjects", [])
    for obj in objs:
        if "placeVisit" in obj:
            pv = obj["placeVisit"]
            loc = pv.get("location", {})
            dur = pv.get("duration", {})
            name = loc.get("name")
            address = loc.get("address")
            lat_e7 = loc.get("latitudeE7")
            lng_e7 = loc.get("longitudeE7")
            if lat_e7 is None or lng_e7 is None:
                continue
            lat = lat_e7 / 1e7
            lng = lng_e7 / 1e7
            start_ts = dur.get("startTimestamp")
            end_ts = dur.get("endTimestamp")
            if start_ts:
                try:
                    utc_start = to_utc_datetime_from_rfc3339(start_ts)
                    out.append({
                        "utc_datetime": utc_start,
                        "latitude": lat,
                        "longitude": lng,
                        "accuracy_m": None,
                        "event": "placeVisitStart",
                        "name": name,
                        "address": address,
                        "source": "semantic",
                    })
                except Exception:
                    pass
            if end_ts:
                try:
                    utc_end = to_utc_datetime_from_rfc3339(end_ts)
                    out.append({
                        "utc_datetime": utc_end,
                        "latitude": lat,
                        "longitude": lng,
                        "accuracy_m": None,
                        "event": "placeVisitEnd",
                        "name": name,
                        "address": address,
                        "source": "semantic",
                    })
                except Exception:
                    pass

        if "activitySegment" in obj:
            seg = obj["activitySegment"]
            dur = seg.get("duration", {})
            start_ts = dur.get("startTimestamp")
            end_ts = dur.get("endTimestamp")

            # activitySegment can have startLocation/endLocation with lat/lng E7
            def loc_to_latlng(key):
                L = seg.get(key, {})
                le7 = L.get("latitudeE7")
                loe7 = L.get("longitudeE7")
                if le7 is None or loe7 is None:
                    return None, None
                return le7 / 1e7, loe7 / 1e7

            start_lat, start_lng = loc_to_latlng("startLocation")
            end_lat, end_lng = loc_to_latlng("endLocation")

            if start_ts and start_lat is not None:
                try:
                    utc_start = to_utc_datetime_from_rfc3339(start_ts)
                    out.append({
                        "utc_datetime": utc_start,
                        "latitude": start_lat,
                        "longitude": start_lng,
                        "accuracy_m": None,
                        "event": "segmentStart",
                        "name": None,
                        "address": None,
                        "source": "semantic",
                    })
                except Exception:
                    pass

            if end_ts and end_lat is not None:
                try:
                    utc_end = to_utc_datetime_from_rfc3339(end_ts)
                    out.append({
                        "utc_datetime": utc_end,
                        "latitude": end_lat,
                        "longitude": end_lng,
                        "accuracy_m": None,
                        "event": "segmentEnd",
                        "name": None,
                        "address": None,
                        "source": "semantic",
                    })
                except Exception:
                    pass

    return out


def detect_format(data: Dict[str, Any]) -> str:
    if "locations" in data:
        return "classic"
    if "timelineObjects" in data:
        return "semantic"
    # Some exports may have a top-level key like "locations" nested differently; default try classic first
    return "unknown"


def ensure_outdir(path: str) -> None:
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)


def write_kml(df: pd.DataFrame, out_path: str) -> None:
    """Write a simple KML with placemarks for each row."""
    # Build KML text manually to avoid extra dependencies
    def esc(s: str) -> str:
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    rows = []
    for _, r in df.iterrows():
        name = r.get("name") if pd.notna(r.get("name")) else r.get("event")
        desc_parts = []
        if pd.notna(r.get("address")):
            desc_parts.append(f"Address: {r['address']}")
        if pd.notna(r.get("local_datetime")):
            desc_parts.append(f"Local time: {r['local_datetime']}")
        if pd.notna(r.get("utc_datetime")):
            desc_parts.append(f"UTC time: {r['utc_datetime']}")
        desc = esc(" | ".join(desc_parts))
        rows.append(f"""
  <Placemark>
    <name>{esc(str(name))}</name>
    <description>{desc}</description>
    <Point>
      <coordinates>{r['longitude']},{r['latitude']},0</coordinates>
    </Point>
  </Placemark>""")

    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document>
  <name>Filtered Locations</name>
  {''.join(rows)}
</Document>
</kml>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(kml)


def main():
    ap = argparse.ArgumentParser(description="Filter Google Takeout Location History JSON by date range.")
    ap.add_argument("--input", required=True, help="Path to JSON file from Google Takeout (classic or semantic).")
    ap.add_argument("--start", required=True, help="Start date (YYYY-MM-DD) in your local timezone.")
    ap.add_argument("--end", required=True, help="End date (YYYY-MM-DD) inclusive, in your local timezone.")
    ap.add_argument("--tz", default="Asia/Karachi", help="IANA timezone name for local filtering (default: Asia/Karachi).")
    ap.add_argument("--outdir", default=".", help="Output directory (will be created if missing).")
    args = ap.parse_args()

    # Parse local start/end as naive dates, then localize to tz and expand to full-day range
    try:
        tz = pd.Timestamp.now(tz=args.tz).tz  # get tzinfo from pandas
    except Exception:
        raise SystemExit(f"Invalid timezone '{args.tz}'. Try something like 'Asia/Karachi' or 'UTC'.")

    try:
        start_local = pd.to_datetime(args.start).replace(tzinfo=None)
        end_local = pd.to_datetime(args.end).replace(tzinfo=None)
    except Exception:
        raise SystemExit("Start/End must be in YYYY-MM-DD format.")

    # Full-day inclusive range in local time
    start_local_dt = pd.Timestamp(start_local, tz=args.tz).to_pydatetime()
    end_local_dt = (pd.Timestamp(end_local, tz=args.tz) + pd.Timedelta(hours=23, minutes=59, seconds=59)).to_pydatetime()

    # Read JSON
    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    fmt = detect_format(data)

    rows: List[Dict[str, Any]] = []
    if fmt == "classic":
        rows = parse_classic_locations(data)
    elif fmt == "semantic":
        rows = parse_semantic_timeline(data)
    else:
        # Try both parsers as fallback
        rows = parse_classic_locations(data)
        if not rows:
            rows = parse_semantic_timeline(data)
        if not rows:
            raise SystemExit("Unrecognized JSON format. Neither 'locations' nor 'timelineObjects' found.")

    if not rows:
        raise SystemExit("No points found in the JSON.")

    df = pd.DataFrame(rows)

    # Ensure timezone-aware UTC then convert to local tz for filtering
    df["utc_datetime"] = pd.to_datetime(df["utc_datetime"], utc=True)
    df["local_datetime"] = df["utc_datetime"].dt.tz_convert(args.tz)

    # Filter by local date range
    mask = (df["local_datetime"] >= start_local_dt) & (df["local_datetime"] <= end_local_dt)
    filtered = df.loc[mask].copy()

    # Sort by time
    filtered.sort_values("local_datetime", inplace=True)

    # Prepare outputs
    ensure_outdir(args.outdir)
    csv_path = os.path.join(args.outdir, "filtered_locations.csv")
    xlsx_path = os.path.join(args.outdir, "filtered_locations.xlsx")
    kml_path = os.path.join(args.outdir, "filtered_locations.kml")

    # Save CSV & Excel
    # Select column order
    cols = ["local_datetime", "utc_datetime", "latitude", "longitude", "accuracy_m", "event", "name", "address", "source"]
    present_cols = [c for c in cols if c in filtered.columns]
    filtered.to_csv(csv_path, index=False)
    filtered.to_excel(xlsx_path, index=False)

    # Save KML (only if there are rows)
    if not filtered.empty:
        write_kml(filtered, kml_path)

    # Also write a simple daily summary
    filtered["date_local"] = filtered["local_datetime"].dt.date
    daily = (filtered.groupby("date_local")
             .agg(points=("local_datetime", "count"),
                  first_time=("local_datetime", "min"),
                  last_time=("local_datetime", "max"))
             .reset_index())
    daily_csv_path = os.path.join(args.outdir, "daily_summary.csv")
    daily.to_csv(daily_csv_path, index=False)

    print(f"Done. Wrote:\n- {csv_path}\n- {xlsx_path}\n- {kml_path}\n- {daily_csv_path}\n")
    print("Tip: Open the KML in Google Earth to visualize points.")

if __name__ == "__main__":
    main()
