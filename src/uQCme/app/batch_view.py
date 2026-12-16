"""Batch navigation for existing dashboard views."""

from urllib.parse import parse_qsl, urlencode, urlsplit

import pandas as pd
import streamlit as st

from uQCme.core.config import APIDataSource
from uQCme.core.exceptions import ConfigError, DataLoadError
from uQCme.core.loader import load_data_from_api

API_BATCH_KEY = "uqcme_api_batch"
BATCH_KEY = "uqcme_selected_batch"


# Keep column preferences while discarding row positions and filters from the last view.
def clear_batch_state():
    for key in list(st.session_state):
        if key in {"selected_samples", "data_preview_table"} or key.startswith(
            ("filter_", "range_", "search_")
        ):
            del st.session_state[key]


# Only offer identifiers present in this table. Never fetch a different data source.
def select_loaded_batch(data: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    previous = st.session_state.get(BATCH_KEY)
    if "BatchID" not in data or not data.columns.is_unique:
        if previous is not None:
            st.session_state.pop(BATCH_KEY, None)
            clear_batch_state()
        return data, False

    labels = data["BatchID"].astype("string").str.strip()
    counts = labels[labels.notna() & labels.ne("")].value_counts(sort=False)
    if previous is not None and (len(counts) < 2 or previous not in counts.index):
        st.session_state.pop(BATCH_KEY, None)
        clear_batch_state()

    if len(counts) < 2:
        return data, False

    def label(batch):
        if batch is None:
            return f"All loaded batches ({len(data)})"
        return f"{batch} ({counts[batch]})"

    selected = st.sidebar.selectbox(
        "Select batch",
        options=[None, *counts.index],
        format_func=label,
        key=BATCH_KEY,
        on_change=clear_batch_state,
    )
    if selected is None:
        return data, True
    return data.loc[labels.eq(selected)], True


# Leave latest selection to the service, preserving all other query parameters.
def batch_url(url: str, selected: str | None) -> str:
    parsed = urlsplit(url)
    pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k != "batchIDs"
    ]
    if selected and selected != "latest":
        pairs.append(("batchIDs", selected))
    return parsed._replace(query=urlencode(pairs)).geturl()


# Include credentials and project headers in the cache key.
@st.cache_data(ttl=300, show_spinner=False)
def batch_labels(
    url: str, token: str | None, headers: dict[str, str]
) -> dict[str, str]:
    rows = load_data_from_api(url, bearer_token=token, custom_headers=headers)
    if rows.empty:
        return {}
    if not {"BatchID", "Samples"}.issubset(rows.columns):
        raise ValueError("Invalid catalogue")
    labels = {}
    for batch, count in rows[["BatchID", "Samples"]].itertuples(index=False, name=None):
        if pd.isna(batch) or not str(batch).strip() or pd.isna(count):
            raise ValueError("Invalid catalogue entry")
        labels[str(batch)] = f"{batch} ({count} samples)"
    return labels


# Keep shared links synchronized when the user changes the dropdown.
def change_api_batch(browser_key: str):
    selected = st.session_state[API_BATCH_KEY]
    if selected == "latest":
        if browser_key in st.query_params:
            del st.query_params[browser_key]
    else:
        st.query_params[browser_key] = selected
    clear_batch_state()


# Keep the selected entry accessible even if it has aged out of the catalogue.
def render_api_batches(
    catalogue: APIDataSource, origin: str, browser_key: str, data: pd.DataFrame
):
    selected = st.query_params.get(browser_key) or "latest"
    latest_key = "uqcme_latest_batch_name"
    if selected == "latest":
        st.session_state.pop(latest_key, None)
        if "BatchID" in data and data.columns.is_unique:
            ids = data["BatchID"].dropna().unique()
            if len(ids) == 1:
                st.session_state[latest_key] = str(ids[0])
    latest = st.session_state.get(latest_key, "automatic")
    try:
        target = urlsplit(catalogue.url)
        base = urlsplit(origin)
        if (
            target.scheme not in {"http", "https"}
            or not target.hostname
            or target.username is not None
            or (target.scheme, target.netloc) != (base.scheme, base.netloc)
        ):
            raise ValueError("Invalid catalogue origin")
        labels = batch_labels(catalogue.url, catalogue.bearer_token, catalogue.headers)
    except (ConfigError, DataLoadError, ValueError, TypeError):
        st.sidebar.warning("Could not load the recent batch list.")
        labels = {}
    labels.pop("latest", None)
    labels = {"latest": f"Latest batch ({latest})", **labels}
    labels.setdefault(selected, f"{selected} (selected)")
    if st.session_state.get(API_BATCH_KEY) != selected:
        clear_batch_state()
        st.session_state[API_BATCH_KEY] = selected
    st.sidebar.selectbox(
        "Select sequencing batch",
        options=list(labels),
        format_func=labels.__getitem__,
        key=API_BATCH_KEY,
        on_change=change_api_batch,
        args=(browser_key,),
    )
