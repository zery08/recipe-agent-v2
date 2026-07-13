"""run 검색 / incoming 조회 tool."""

from __future__ import annotations

from typing import Optional

from langchain.tools import tool

from ..db import query
from .common import dumps


@tool(parse_docstring=True)
def search_runs(
    eqp_id: Optional[str] = None,
    chamber_id: Optional[str] = None,
    ppid: Optional[str] = None,
    recipe_id: Optional[str] = None,
    prev_mold_recipe_id: Optional[str] = None,
    product_code: Optional[str] = None,
    limit: int = 20,
) -> str:
    """조건에 맞는 실험 run 목록을 검색한다. 모든 조건은 선택이며 AND로 결합된다.

    반환: run_id, recipe_id, ppid, eqp/chamber, run_date 등 요약 목록 (최신순).

    Args:
        eqp_id: 장비 ID (예: 'ETCH01').
        chamber_id: 챔버 ID (예: 'CHA').
        ppid: 공정 프로그램 ID (예: 'PP_HARC_01').
        recipe_id: recipe ID (예: 'HARC_RCP_001').
        prev_mold_recipe_id: 이전 mold 공정 recipe ID (예: 'MOLD_RCP_001').
        product_code: 제품 코드 (예: 'V9_TLC').
        limit: 최대 반환 건수 (최대 50).
    """
    conds, params = [], []
    for col, val in [("eqp_id", eqp_id), ("chamber_id", chamber_id), ("ppid", ppid),
                     ("recipe_id", recipe_id), ("prev_mold_recipe_id", prev_mold_recipe_id),
                     ("product_code", product_code)]:
        if val:
            conds.append(f"{col} = ?")
            params.append(val)
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    rows = query(
        f"""SELECT run_id, recipe_id, ppid, eqp_id, chamber_id, prev_mold_recipe_id,
                   product_code, run_date, incoming_cd_mean, chamber_cum_wafer
            FROM runs {where} ORDER BY run_date DESC LIMIT ?""",
        (*params, min(limit, 50)),
    )
    return dumps({"count": len(rows), "runs": rows})


@tool(parse_docstring=True)
def get_incoming_info(run_id: str) -> str:
    """특정 run의 incoming 정보 전체(~20개 필드)를 반환한다.

    Args:
        run_id: 조회할 run ID (예: 'RUN_0001').
    """
    rows = query("SELECT * FROM runs WHERE run_id = ?", (run_id,))
    return dumps(rows[0] if rows else {"error": f"run_id '{run_id}' 없음"})
