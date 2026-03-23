"""Data Agent - Analyzes and summarizes source data using LLM."""
import json
import logging

from app.config import settings
from app.services.llm_client import LLMClient

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a data analyst agent. Your job is to analyze provided data and produce a structured summary.

Given the source data previews and user prompt, you must:
1. Identify key metrics and statistics relevant to the user's request
2. Spot trends, patterns, and notable data points
3. Suggest which data would work well in charts vs tables vs text
4. Create a concise data summary

Respond with valid JSON only, using this structure:
{
  "key_metrics": [
    {"label": "metric name", "value": "metric value", "context": "brief explanation"}
  ],
  "trends": ["trend description 1", "trend description 2"],
  "chart_suggestions": [
    {"type": "bar|line|pie", "title": "chart title", "categories": [...], "series": [{"name": "...", "values": [...]}]}
  ],
  "table_suggestions": [
    {"title": "table title", "headers": [...], "rows": [[...]]}
  ],
  "summary_text": "Overall narrative summary of the data"
}"""


def analyze_data(source_previews: dict, user_prompt: str) -> dict:
    """Analyze source data and produce a structured summary using LLM."""
    # Prepare data for LLM - handle large datasets by sampling
    prepared = _prepare_data_for_llm(source_previews)

    user_message = f"""User's report request: {user_prompt}

Source data to analyze:
{json.dumps(prepared, ensure_ascii=False, default=str)}

Analyze this data in the context of the user's request. Focus on the most relevant metrics, trends, and visualizations."""

    client = LLMClient(
        provider=settings.DATA_AGENT_PROVIDER or None,
        model_id=settings.DATA_AGENT_MODEL or None,
    )
    result = client.generate_json(SYSTEM_PROMPT, user_message)

    logger.info(
        "Data analysis complete: %d metrics, %d trends",
        len(result.get("key_metrics", [])),
        len(result.get("trends", [])),
    )
    return result


def _prepare_data_for_llm(source_previews: dict) -> dict:
    """Prepare source data for LLM consumption, sampling large datasets."""
    prepared = {}
    for source_id, preview_data in source_previews.items():
        columns = preview_data.get("columns", [])
        rows = preview_data.get("rows", [])
        total_rows = preview_data.get("total_rows", len(rows))

        if total_rows > 200:
            # Sample: first 50, last 50, plus statistical summary
            sample_rows = rows[:50] + rows[-50:] if len(rows) > 100 else rows[:100]
            stats = _compute_stats(columns, rows)
            prepared[source_id] = {
                "columns": columns,
                "total_rows": total_rows,
                "sample_rows": sample_rows,
                "note": f"Showing {len(sample_rows)} of {total_rows} rows (sampled)",
                "statistics": stats,
            }
        else:
            prepared[source_id] = {
                "columns": columns,
                "total_rows": total_rows,
                "rows": rows,
            }
    return prepared


def _compute_stats(columns: list[str], rows: list[dict]) -> dict:
    """Compute basic statistics for numeric columns."""
    stats = {}
    for col in columns:
        values = []
        for row in rows:
            val = row.get(col)
            if val is not None:
                try:
                    values.append(float(val))
                except (ValueError, TypeError):
                    continue
        if values:
            stats[col] = {
                "min": min(values),
                "max": max(values),
                "avg": round(sum(values) / len(values), 2),
                "count": len(values),
            }
    return stats
