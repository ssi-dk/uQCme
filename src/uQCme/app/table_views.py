"""Presentation helpers for existing dashboard table columns."""

import pandas as pd
import plotly.express as px

from uQCme.core.config import TableChartConfig


# Preserve configured order and omit groups that have no displayable columns.
def resolve_groups(groups: dict[str, list[str]], fields: dict[str, dict]) -> dict:
    resolved = {}
    for heading, columns in groups.items():
        available = [fields[name] for name in columns if name in fields]
        if available:
            resolved[heading] = available
    return resolved


# Draw only existing, selectable columns. No derived fields are added to the table.
def table_figure(data: pd.DataFrame, spec: TableChartConfig, labels: dict[str, str]):
    value = spec.column
    group = spec.group_by
    names = [value] if group is None else [value, group]
    if not data.columns.is_unique or not all(
        name in labels and name in data for name in names
    ):
        return None
    rows = data[names].dropna().copy()
    if rows.empty:
        return None
    if group is not None:
        rows[group] = rows[group].astype(str)
    if spec.kind == "box":
        rows[value] = pd.to_numeric(rows[value], errors="coerce")
        rows = rows.dropna()
        if rows.empty:
            return None
        return px.box(rows, x=group, y=value, points="all", labels=labels)
    rows[value] = rows[value].astype(str)
    # A single summary is one horizontal stack, split by the displayed category.
    axis = rows[group] if group is not None else [labels[value]] * len(rows)
    figure = px.histogram(
        rows, y=axis, color=value, orientation="h", barmode="stack", labels=labels
    )
    figure.update_yaxes(type="category", title_text=labels[group] if group else None)
    figure.update_layout(legend={"orientation": "h", "y": -0.25})
    return figure
