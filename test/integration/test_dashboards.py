"""The Superset dashboard bundle (helm/.../files/lsr-dashboards.zip) against the reporting views.

Every chart's grouping and metrics run as SQL on the views it reads, so a chart
that names a column the view lacks, or a metric Postgres refuses, fails here
rather than as an empty tile in Superset; and the bundle's datasets must list
the views' current columns (rebuild it with scripts/build_dashboards.py when a
view changes).
"""

import io
import zipfile
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text

pytestmark = pytest.mark.asyncio(loop_scope="session")

BUNDLE = Path(__file__).resolve().parents[2] / "helm/openg2p-livestock-registry/files/lsr-dashboards.zip"


def _bundle() -> dict:
    with zipfile.ZipFile(io.BytesIO(BUNDLE.read_bytes())) as z:
        return {name: yaml.safe_load(z.read(name)) for name in z.namelist()}


def _parts(kind: str, files: dict) -> list:
    return [doc for name, doc in files.items() if f"/{kind}/" in name]


async def test_the_datasets_are_the_views_as_they_are(database):
    files = _bundle()
    datasets = _parts("datasets", files)
    assert {d["table_name"] for d in datasets} == {"lsr_rpt_animal", "lsr_rpt_event", "lsr_rpt_vaccination_coverage"}
    async with database.connect() as conn:
        for dataset in datasets:
            columns = list((await conn.execute(text(
                "SELECT a.attname FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
                "WHERE c.relname = :v AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum"),
                {"v": dataset["table_name"]})).scalars())
            assert [c["column_name"] for c in dataset["columns"]] == columns, (
                f"{dataset['table_name']} changed: rebuild the bundle (scripts/build_dashboards.py)")


async def test_every_chart_runs_on_its_view(database):
    files = _bundle()
    datasets = {d["uuid"]: d for d in _parts("datasets", files)}
    charts = _parts("charts", files)
    assert len(charts) >= 20
    async with database.connect() as conn:
        for chart in charts:
            params = chart["params"]
            dataset = datasets[chart["dataset_uuid"]]
            columns = {c["column_name"] for c in dataset["columns"]}
            dims = ([params["x_axis"]] if params.get("x_axis") else []) + list(params.get("groupby") or [])
            assert set(dims) <= columns, (chart["slice_name"], dims)
            metrics = params.get("metrics") or [params["metric"]]
            select = [f'"{d}"' for d in dims] + [m["sqlExpression"] for m in metrics]
            sql = f'SELECT {", ".join(select)} FROM {dataset["table_name"]}'
            if dims:
                sql += " GROUP BY " + ", ".join(f'"{d}"' for d in dims)
            await conn.execute(text(sql))  # raises on a bad column or metric


async def test_every_dashboard_places_its_charts(database):
    files = _bundle()
    charts = {c["uuid"] for c in _parts("charts", files)}
    dashboards = _parts("dashboards", files)
    assert {d["dashboard_title"] for d in dashboards} == {
        "Livestock Overview", "Vaccination and Animal Health", "Sales and Deaths"}
    placed = set()
    for dashboard in dashboards:
        tiles = [v["meta"]["uuid"] for v in dashboard["position"].values()
                 if isinstance(v, dict) and v.get("type") == "CHART"]
        assert tiles and set(tiles) <= charts
        placed |= set(tiles)
        names = {f["name"] for f in dashboard["metadata"]["native_filter_configuration"]}
        assert names == {"Region", "Species"}
    assert placed == charts  # every chart is on a dashboard
