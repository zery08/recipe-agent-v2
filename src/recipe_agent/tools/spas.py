"""SPAS 계측 요약 / 프로파일 / 랭킹 tool."""

from __future__ import annotations

from typing import Literal, Optional

from langchain.tools import tool

from ..db import query
from .common import dumps


@tool(parse_docstring=True)
def get_spas_summary(run_id: str, item: Optional[str] = None) -> str:
    """run의 SPAS 계측 요약: item × zone별 mean/min/max/std (word line 전체 집계).

    Args:
        run_id: 조회할 run ID.
        item: 이 계측 item만 요약 (예: 'MIN_CD_IH'). 없으면 전체 item.
    """
    conds, params = ["run_id = ?"], [run_id]
    if item:
        conds.append("item = ?")
        params.append(item)
    rows = query(
        f"""SELECT item, zone, ROUND(AVG(value),3) mean, ROUND(MIN(value),3) min,
                   ROUND(MAX(value),3) max,
                   ROUND(SQRT(AVG(value*value) - AVG(value)*AVG(value)),3) std
            FROM spas WHERE {' AND '.join(conds)}
            GROUP BY item, zone ORDER BY item, zone""", tuple(params))
    if not rows:
        return dumps({"error": f"run_id '{run_id}' 계측 데이터 없음"})
    return dumps({"run_id": run_id, "summary": rows})


@tool(parse_docstring=True)
def get_spas_profile(run_id: str, item: str, zone: Optional[str] = None) -> str:
    """특정 계측 item의 word line 방향 프로파일(깊이 방향 trend)을 반환한다.

    Args:
        run_id: 조회할 run ID.
        item: 계측 item (예: 'DEPTH').
        zone: 이 zone의 WL별 값 (예: 'C'). 없으면 zone 평균의 WL별 값.
    """
    if zone:
        rows = query(
            """SELECT word_line, ROUND(value,3) value FROM spas
               WHERE run_id=? AND item=? AND zone=?
               ORDER BY CAST(SUBSTR(word_line,3) AS INTEGER)""",
            (run_id, item, zone))
    else:
        rows = query(
            """SELECT word_line, ROUND(AVG(value),3) value FROM spas
               WHERE run_id=? AND item=? GROUP BY word_line
               ORDER BY CAST(SUBSTR(word_line,3) AS INTEGER)""",
            (run_id, item))
    if not rows:
        return dumps({"error": "데이터 없음. run_id/item/zone 확인"})
    return dumps({"run_id": run_id, "item": item, "zone": zone or "ALL(avg)",
                  "profile": rows})


@tool(parse_docstring=True)
def rank_runs_by_item(item: str, target: Optional[float] = None,
                      metric: Literal["uniformity", "target"] = "uniformity",
                      limit: int = 10) -> str:
    """계측 item 기준으로 우수한 run들을 랭킹한다. recipe 추천의 근거 탐색용.

    메트릭 정의는 고정되어 있다 (재현성 보장). 반환에는 run별 recipe_id와
    incoming 요약이 포함된다.

    Args:
        item: 계측 item (예: 'MIN_CD_IH').
        target: metric='target'일 때 목표값 (필수).
        metric: 'uniformity'는 zone/WL 전체 표준편차가 작은 순 (균일도 우수),
            'target'은 전체 평균이 target에 가까운 순.
        limit: 최대 반환 건수.
    """
    if metric == "target" and target is None:
        return dumps({"error": "metric='target'에는 target 값이 필요"})
    order = ("ABS(AVG(value) - ?)" if metric == "target"
             else "SQRT(AVG(value*value) - AVG(value)*AVG(value))")
    params: tuple = (item, target, limit) if metric == "target" else (item, limit)
    rows = query(
        f"""SELECT s.run_id, r.recipe_id, r.eqp_id, r.chamber_id, r.ppid,
                   r.prev_mold_recipe_id,
                   ROUND(AVG(value),3) mean,
                   ROUND(SQRT(AVG(value*value) - AVG(value)*AVG(value)),3) std
            FROM spas s JOIN runs r ON r.run_id = s.run_id
            WHERE s.item = ?
            GROUP BY s.run_id ORDER BY {order} ASC LIMIT ?""", params)
    return dumps({"item": item, "metric": metric, "target": target, "ranking": rows})
