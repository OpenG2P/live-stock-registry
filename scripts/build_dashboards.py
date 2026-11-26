#!/usr/bin/env python3
"""Build the Livestock Registry's Superset dashboard bundle.

    PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=... LSR_DB=lsr \\
        python3 scripts/build_dashboards.py

writes helm/openg2p-livestock-registry/files/lsr-dashboards.zip, which the chart
ships in a ConfigMap and the platform chart's dashboards Job imports into the
namespace's Superset on every install and upgrade (registry.dashboards), under
per-release names. A developer tool, like build_seed_sql.py: it never runs in a
deployment. It reads the reporting views' columns from a database that has them
(any install of this registry, or the integration tests' database), so the
datasets match the views exactly.

Design notes (as for the Farmer Registry's bundle):

* **Deterministic.** Every asset's UUID is uuid5(namespace, stable key), and the
  ZIP carries fixed timestamps, so a rebuild with unchanged definitions gives
  the same bytes, and a re-import updates the assets instead of duplicating them.
* **Portable chart types only:** big_number_total, pie, echarts_timeseries_bar
  and table, present in both Superset 4.0.1 (deployed) and 6.x.
* **Adhoc metrics**, not metric names: a fresh dataset has one saved metric.
* **Charts read the reporting views** (meta_data/reporting-views/), never the
  register tables. Geography is by position: area_level_2 is the level below
  the country (a region in Ethiopia), so no chart names a country's levels.
"""

from __future__ import annotations

import argparse
import os
import uuid
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "helm/openg2p-livestock-registry/files/lsr-dashboards.zip"

# Fixed namespace for uuid5. Do not change it: the derived asset UUIDs are what
# let a re-import update the existing dashboards instead of duplicating them.
NS = uuid.UUID("15d0da5b-0a1d-4c2e-9b7f-3e8a6c4d2f10")
BUNDLE = "lsr_dashboards"
DB_NAME = "LSR"
SCHEMA = "public"
TIMESTAMP = "2026-11-26T00:00:00+00:00"
ZIP_TIME = (2026, 11, 26, 0, 0, 0)

ANIMAL = "lsr_rpt_animal"
EVENT = "lsr_rpt_event"
COVERAGE = "lsr_rpt_vaccination_coverage"
VIEWS = (ANIMAL, EVENT, COVERAGE)


def uid(*parts) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def slug(name: str, limit: int = 60) -> str:
    """Filename-safe, starting with an alphanumeric: the importer skips files starting with '_'."""
    s = "".join(ch if ch.isalnum() else "_" for ch in name).strip("_")
    return (s or "chart")[:limit]


# ----------------------------------------------------------------- metrics

PCT_FORMAT = ".1%"


def sql_metric(expr, label):
    return {"expressionType": "SQL", "sqlExpression": expr, "label": label, "hasCustomLabel": True}


def ratio(expr, label):
    """A ratio metric (0-1), shown as a percentage by the chart helpers."""
    m = sql_metric(expr, label)
    m["__pct__"] = True
    return m


def _fmt_for(metrics):
    ms = metrics if isinstance(metrics, list) else [metrics]
    flags = [bool(m.pop("__pct__", False)) if isinstance(m, dict) else False for m in ms]
    return PCT_FORMAT if flags and all(flags) else "SMART_NUMBER"


def events(kind, label, last_12_months=False):
    """Count of current events of one kind, optionally in the last 12 months."""
    since = " AND occurred_on >= current_date - 365" if last_12_months else ""
    return sql_metric(f"COUNT(*) FILTER (WHERE activity_type = '{kind}'{since})", label)


ALIVE = sql_metric("COUNT(*) FILTER (WHERE is_alive)", "Animals")
ANIMALS = sql_metric("COUNT(*)", "Animals")
OWNERS = sql_metric("COUNT(DISTINCT owner_farmer_id) FILTER (WHERE is_alive)", "Owners")
VACCINATED_SHARE = ratio("AVG(CASE WHEN vaccinated_last_12_months THEN 1.0 ELSE 0 END) FILTER (WHERE is_alive)",
                         "% vaccinated")
OVERDUE = sql_metric("COUNT(*) FILTER (WHERE vaccination_overdue)", "Overdue")

# ------------------------------------------------------------------ charts


def big(name, dataset, metric, subheader=""):
    return {"name": name, "dataset": dataset, "viz_type": "big_number_total",
            "params": {"metric": metric, "subheader": subheader, "y_axis_format": _fmt_for(metric)}}


def bar(name, dataset, x, metrics, series=None, row_limit=100, sort_desc=True):
    return {"name": name, "dataset": dataset, "viz_type": "echarts_timeseries_bar",
            "params": {"x_axis": x, "metrics": metrics, "groupby": series or [], "row_limit": row_limit,
                       "orientation": "vertical", "x_axis_sort_asc": not sort_desc, "sort_series_type": "sum",
                       "y_axis_format": _fmt_for(metrics), "rich_tooltip": True}}


def pie(name, dataset, groupby, metric, row_limit=25):
    return {"name": name, "dataset": dataset, "viz_type": "pie",
            "params": {"groupby": groupby, "metric": metric, "row_limit": row_limit, "donut": True,
                       "show_labels": True, "label_type": "key_percent", "number_format": _fmt_for(metric)}}


def table(name, dataset, groupby, metrics, row_limit=200):
    pct_labels = [m["label"] for m in metrics if isinstance(m, dict) and m.get("__pct__")]
    _fmt_for(metrics)
    return {"name": name, "dataset": dataset, "viz_type": "table",
            "params": {"query_mode": "aggregate", "groupby": groupby, "metrics": metrics, "row_limit": row_limit,
                       "include_search": True, "order_desc": True, "server_pagination": False,
                       "column_config": {label: {"d3NumberFormat": PCT_FORMAT} for label in pct_labels}}}


def build_charts():
    """Every chart, by dashboard.

    Which view a chart reads matters:
      ANIMAL   — one row per animal, with its current state. Herd sizes, shares of animals.
      EVENT    — one row per current event. Counts of vaccinations, treatments, sales, deaths.
      COVERAGE — one row per lowest area, species and vaccine (last 12 months).
    """
    d = {}

    d["Livestock Overview"] = [
        big("Living animals", ANIMAL, ALIVE),
        big("Livestock owners", ANIMAL, OWNERS),
        big("% vaccinated in the last 12 months", ANIMAL, VACCINATED_SHARE, "of living animals"),
        big("Animals overdue for vaccination", ANIMAL, OVERDUE, "next dose past due"),
        pie("Animals by species", ANIMAL, ["species"], ALIVE),
        pie("Animal status", ANIMAL, ["animal_status"], ANIMALS),
        bar("Animals by region and species", ANIMAL, "area_level_2_name", [ALIVE], series=["species"]),
        bar("Animals by species and sex", ANIMAL, "species", [ALIVE], series=["sex"]),
        table("Herd by region", ANIMAL, ["area_level_2_name"],
              [ALIVE, OWNERS, VACCINATED_SHARE, OVERDUE,
               sql_metric("COUNT(*) FILTER (WHERE NOT is_alive)", "Died")]),
    ]

    vaccinations = events("VACCINATED", "Vaccinations")
    treatments = events("TREATED", "Treatments")
    d["Vaccination and Animal Health"] = [
        big("Vaccinations in the last 12 months", EVENT, events("VACCINATED", "Vaccinations", True)),
        big("Treatments in the last 12 months", EVENT, events("TREATED", "Treatments", True)),
        big("% of vaccinations verified", EVENT,
            ratio("AVG(CASE WHEN verification_status = 'VERIFIED' THEN 1.0 ELSE 0 END) "
                  "FILTER (WHERE activity_type = 'VACCINATED')", "% verified")),
        bar("Vaccinations by vaccine", EVENT, "vaccine", [vaccinations]),
        bar("Vaccinations by month", EVENT, "occurred_month", [vaccinations], sort_desc=False),
        table("Vaccination coverage by region, species and vaccine", COVERAGE,
              ["area_level_2_name", "species", "vaccine"],
              [sql_metric("SUM(animals)", "Living animals"),
               sql_metric("SUM(vaccinated_animals)", "Vaccinated"),
               ratio("SUM(vaccinated_animals)::numeric / NULLIF(SUM(animals), 0)", "Coverage")]),
        bar("Treatments by disease or condition", EVENT, "condition", [treatments]),
        pie("Vaccinations by vet cadre", EVENT, ["vet_cadre"], vaccinations),
    ]

    sales = events("SOLD", "Sales")
    deaths = events("DIED", "Deaths")
    d["Sales and Deaths"] = [
        big("Sales in the last 12 months", EVENT, events("SOLD", "Sales", True)),
        big("Deaths in the last 12 months", EVENT, events("DIED", "Deaths", True)),
        pie("Deaths by cause", EVENT, ["cause"], deaths),
        bar("Deaths by month", EVENT, "occurred_month", [deaths], sort_desc=False),
        bar("Sales by buyer", EVENT, "buyer_type", [sales]),
        table("Sales by species", EVENT, ["species"],
              [sales, sql_metric("AVG(price) FILTER (WHERE activity_type = 'SOLD')", "Average price")]),
    ]
    return d


# Native filters per dashboard: (column, label), on the dataset most of its charts read.
FILTERS = [("area_level_2_name", "Region"), ("species", "Species")]

# ----------------------------------------------------------- YAML emitters


def column_entry(name, dtype):
    t = (dtype or "").upper()
    if "INT" in t:
        gen, is_dttm = "BIGINT", False
    elif any(k in t for k in ("DOUBLE", "NUMERIC", "REAL")):
        gen, is_dttm = "DOUBLE PRECISION", False
    elif "BOOL" in t:
        gen, is_dttm = "BOOLEAN", False
    elif "TIMESTAMP" in t or "DATE" in t:
        gen, is_dttm = "TIMESTAMP WITHOUT TIME ZONE", True
    else:
        gen, is_dttm = "VARCHAR", False
    return {"column_name": name, "verbose_name": None, "is_dttm": is_dttm, "is_active": True, "type": gen,
            "advanced_data_type": None, "groupby": True, "filterable": True, "expression": None,
            "description": None, "python_date_format": None, "extra": None}


def dataset_yaml(name, db_uuid, columns):
    return {"table_name": name, "main_dttm_col": None, "description": f"Livestock Registry reporting view {name}",
            "default_endpoint": None, "offset": 0, "cache_timeout": None, "schema": SCHEMA, "sql": None,
            "params": None, "template_params": None, "filter_select_enabled": True, "fetch_values_predicate": None,
            "extra": None, "normalize_columns": False, "always_filter_main_dttm": False,
            "uuid": uid("dataset", name),
            "metrics": [{"metric_name": "count", "verbose_name": "COUNT(*)", "metric_type": "count",
                         "expression": "COUNT(*)", "description": None, "d3format": None, "currency": None,
                         "extra": None, "warning_text": None}],
            "columns": columns, "version": "1.0.0", "database_uuid": db_uuid}


def chart_yaml(c, dataset_uuids):
    params = dict(c["params"])
    params.update({"datasource": f"{dataset_uuids[c['dataset']]}__table", "viz_type": c["viz_type"]})
    return {"slice_name": c["name"], "description": c.get("description"), "certified_by": None,
            "certification_details": None, "viz_type": c["viz_type"],
            # A mapping, not a JSON string: the YAML import format wants it structured.
            "params": params, "query_context": None, "cache_timeout": None, "uuid": uid("chart", c["name"]),
            "version": "1.0.0", "dataset_uuid": dataset_uuids[c["dataset"]]}


def dashboard_yaml(title, charts, filters):
    """Charts laid out on the 12-column grid (big numbers 3 wide, the rest 6), with native filters."""
    pos = {"DASHBOARD_VERSION_KEY": "v2",
           "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
           "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]}}
    row, used, index = [], 0, 0

    def flush():
        nonlocal row, used, index
        if not row:
            return
        rid = f"ROW-{index}"
        pos[rid] = {"type": "ROW", "id": rid, "children": [c[0] for c in row], "parents": ["ROOT_ID", "GRID_ID"],
                    "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        pos["GRID_ID"]["children"].append(rid)
        for cid, meta in row:
            meta["parents"] = ["ROOT_ID", "GRID_ID", rid]
            pos[cid] = meta
        row, used, index = [], 0, index + 1

    for i, c in enumerate(charts):
        width = 3 if c["viz_type"] == "big_number_total" else 6
        height = 30 if c["viz_type"] == "big_number_total" else 50
        if c["viz_type"] == "table":
            width = 12
        if used + width > 12:
            flush()
        cid = f"CHART-{i}"
        row.append((cid, {"type": "CHART", "id": cid, "children": [],
                          "meta": {"chartId": 0, "width": width, "height": height,
                                   "uuid": uid("chart", c["name"]), "sliceName": c["name"]}}))
        used += width
    flush()

    native = [{"id": f"NATIVE_FILTER-{uid('filter', title, col)[:8]}", "name": label, "filterType": "filter_select",
               "targets": [{"datasetUuid": ds, "column": {"name": col}}],
               "defaultDataMask": {"extraFormData": {}, "filterState": {}, "ownState": {}},
               "cascadeParentIds": [], "scope": {"rootPath": ["ROOT_ID"], "excluded": []}, "type": "NATIVE_FILTER",
               "description": "", "chartsInScope": [], "tabsInScope": [],
               "controlValues": {"multiSelect": True, "enableEmptyFilter": False, "searchAllOptions": False,
                                 "inverseSelection": False}}
              for col, label, ds in filters]
    return {"dashboard_title": title, "description": None, "css": "", "slug": None, "uuid": uid("dashboard", title),
            "position": pos,
            "metadata": {"color_scheme": None, "refresh_frequency": 0, "expanded_slices": {},
                         "timed_refresh_immune_slices": [], "cross_filters_enabled": True,
                         "native_filter_configuration": native},
            "version": "1.0.0"}


def fetch_columns(dsn, view):
    import psycopg2

    conn = psycopg2.connect(**dsn)
    with conn.cursor() as cur:
        cur.execute("""
            select a.attname, format_type(a.atttypid, a.atttypmod)
            from pg_class c
            join pg_namespace n on n.oid = c.relnamespace
            join pg_attribute a on a.attrelid = c.oid
            where n.nspname = %s and c.relname = %s and c.relkind in ('r', 'v', 'm')
              and a.attnum > 0 and not a.attisdropped
            order by a.attnum""", (SCHEMA, view))
        cols = [column_entry(r[0], r[1]) for r in cur.fetchall()]
    conn.close()
    if not cols:
        raise SystemExit(f"view {view} not found: run meta_data/reporting-views/ first")
    return cols


def build(dsn, db_name=DB_NAME, sqlalchemy_uri="postgresql+psycopg2://postgres:XXXXX@commons-postgresql:5432/lsr"):
    """The bundle's files: {path in the ZIP: document}."""
    db_uuid = uid("database", db_name)
    ds_uuids = {v: uid("dataset", v) for v in VIEWS}
    files = {f"{BUNDLE}/metadata.yaml": {"version": "1.0.0", "type": "Dashboard", "timestamp": TIMESTAMP}}
    files[f"{BUNDLE}/databases/{db_name}.yaml"] = {
        "database_name": db_name, "sqlalchemy_uri": sqlalchemy_uri, "cache_timeout": None,
        "expose_in_sqllab": True, "allow_run_async": False, "allow_ctas": False, "allow_cvas": False,
        "allow_dml": False, "allow_file_upload": False, "extra": {"allows_virtual_table_explore": True},
        "uuid": db_uuid, "version": "1.0.0"}
    for view in VIEWS:
        files[f"{BUNDLE}/datasets/{db_name}/{view}.yaml"] = dataset_yaml(view, db_uuid, fetch_columns(dsn, view))
    seen = set()
    for title, charts in build_charts().items():
        for c in charts:
            if c["name"] in seen:
                raise SystemExit(f"duplicate chart name: {c['name']!r} (names seed the UUIDs)")
            seen.add(c["name"])
            files[f"{BUNDLE}/charts/{slug(c['name'])}.yaml"] = chart_yaml(c, ds_uuids)
        main = max((c["dataset"] for c in charts), key=[c["dataset"] for c in charts].count)
        files[f"{BUNDLE}/dashboards/{slug(title)}.yaml"] = dashboard_yaml(
            title, charts, [(col, label, ds_uuids[main]) for col, label in FILTERS])
    return files


def write(files, out: Path):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path, doc in files.items():
            info = zipfile.ZipInfo(path, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, yaml.safe_dump(doc, sort_keys=False, allow_unicode=True))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=str(OUT))
    p.add_argument("--sqlalchemy-uri", default="postgresql+psycopg2://postgres:XXXXX@commons-postgresql:5432/lsr",
                   help="connection recorded in the bundle; the dashboards Job replaces it with the release's")
    args = p.parse_args()
    dsn = dict(dbname=os.environ.get("LSR_DB", "lsr"), host=os.environ.get("PGHOST", "localhost"),
               port=os.environ.get("PGPORT", "5432"), user=os.environ.get("PGUSER", "postgres"),
               password=os.environ.get("PGPASSWORD", ""))
    files = build(dsn, sqlalchemy_uri=args.sqlalchemy_uri)
    write(files, Path(args.out))
    charts = build_charts()
    print(f"[bundle] {args.out}: {len(charts)} dashboards, {sum(len(c) for c in charts.values())} charts, "
          f"{len(VIEWS)} datasets")


if __name__ == "__main__":
    main()
