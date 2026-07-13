"""DB 메타데이터 tool."""

from __future__ import annotations

from langchain.tools import tool

from ..db import query
from .common import dumps


@tool(parse_docstring=True)
def get_metadata() -> str:
    """DB에 존재하는 장비/챔버/PPID/step/계측 item·zone·word line 목록을 반환한다.

    어떤 값으로 필터링할 수 있는지 모를 때 가장 먼저 호출한다.
    """
    return dumps({
        "eqp_ids": [r["eqp_id"] for r in query("SELECT DISTINCT eqp_id FROM runs ORDER BY 1")],
        "chamber_ids": [r["chamber_id"] for r in query("SELECT DISTINCT chamber_id FROM runs ORDER BY 1")],
        "ppids": [r["ppid"] for r in query("SELECT DISTINCT ppid FROM runs ORDER BY 1")],
        "recipe_count": query("SELECT COUNT(*) n FROM recipes")[0]["n"],
        "run_count": query("SELECT COUNT(*) n FROM runs")[0]["n"],
        "step_groups": [r["step_group"] for r in query("SELECT DISTINCT step_group FROM recipe_steps ORDER BY 1")],
        "spas_items": [r["item"] for r in query("SELECT DISTINCT item FROM spas ORDER BY 1")],
        "zones": [r["zone"] for r in query("SELECT DISTINCT zone FROM spas ORDER BY 1")],
        "word_lines": [r["word_line"] for r in query("SELECT DISTINCT word_line FROM spas ORDER BY 1")],
    })
