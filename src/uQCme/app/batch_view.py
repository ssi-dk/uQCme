"""Batch navigation within a table that is already on screen."""

import pandas as pd
import streamlit as st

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
