"""읽기 전용 SQL escape hatch tool."""

from __future__ import annotations

from langchain.tools import tool

from ..db import query
from .common import dumps


@tool(parse_docstring=True)
def run_sql(sql: str) -> str:
    """읽기 전용 SQL을 직접 실행한다 (SELECT만 허용, 최대 100 rows).

    다른 tool로 표현할 수 없는 일회성 복합 분석(join/집계)에만 사용.
    균일도 랭킹·recipe 비교처럼 전용 tool이 있는 분석은 메트릭 정의가
    고정된 전용 tool을 써야 결과가 재현된다.

    스키마:
      recipes(recipe_id PK, recipe_name, process, version, created_at)
      recipe_steps(step_id PK, recipe_id, step_order, step_name, step_group)
        -- step_name은 recipe마다 표기가 다름(ME1/MAIN_ETCH/M/E1).
        -- 검색/조인은 반드시 정규화된 step_group 사용
      step_params(step_id, param_name, param_value, unit)
      runs(run_id PK, recipe_id, ppid, eqp_id, chamber_id, prev_mold_recipe_id,
           prev_mold_ppid, lot_id, wafer_id, slot_no, run_date, product_code,
           layer, route_id, mask_type, film_thickness_in, incoming_cd_mean,
           incoming_cd_sigma, chamber_cum_wafer, days_since_pm, esc_temp_offset)
      spas(run_id, zone, word_line, item, value)  -- 200k rows, 집계해서 조회할 것

    주의: word_line은 텍스트라 숫자 정렬은
    ORDER BY CAST(SUBSTR(word_line,3) AS INTEGER). 표준편차는
    SQRT(AVG(v*v)-AVG(v)*AVG(v)) (SQLite에 STDDEV 없음).

    Args:
        sql: 실행할 SELECT 문.
    """
    if not sql.strip().lower().startswith("select"):
        return dumps({"error": "SELECT 문만 허용됩니다"})
    try:
        rows = query(sql)
    except Exception as e:  # noqa: BLE001 - 에러를 LLM에게 그대로 전달
        return dumps({"error": str(e)})
    return dumps({"count": len(rows), "rows": rows[:100],
                  "truncated": len(rows) > 100})
