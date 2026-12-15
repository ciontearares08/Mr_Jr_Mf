"""The health summary on the overview page (S9-05, S6-13).

prompt.py turns an overview into the facts and the instructions for an LLM.
checks.py finds the problems in a summary text, so the app can fall back to
the template (api.alerts.texts.field_summary) when the LLM text is bad. The
benchmark in scripts/summary_bench uses both.
"""
