"""실험(run) 단위 결과 요약 tool."""

from __future__ import annotations

from langchain.tools import tool

from ..db import query
from .common import dumps

# incoming 이상 징후 판정 기준 (mock 데이터 분포 기준의 예시 임계값)
FLAG_RULES = [
    ("chamber_cum_wafer", lambda v: v > 7000, "PM 이후 누적 wafer 많음 (chamber 노화 의심)"),
    ("chamber_cum_wafer", lambda v: v < 300, "PM 직후 (chamber 미안정 가능)"),
    ("days_since_pm", lambda v: v > 40, "PM 경과일 김"),
    ("esc_temp_offset", lambda v: abs(v) > 2.0, "ESC 온도 offset 큼"),
    ("incoming_cd_sigma", lambda v: v > 2.5, "incoming CD 산포 큼"),
]


@tool(parse_docstring=True)
def get_run_report(run_id: str) -> str:
    """실험(run) 1건의 결과를 한 번에 요약한다: incoming 핵심 정보 + recipe step
    구성 + 전체 계측 item 요약 + incoming 이상 징후 flag.

    특정 실험의 전반적인 상태를 빠르게 파악할 때 사용한다. item×zone 상세는
    get_spas_summary, WL 프로파일은 get_spas_profile로 이어서 본다.

    Args:
        run_id: 요약할 run ID (예: 'RUN_0001').
    """
    runs = query("SELECT * FROM runs WHERE run_id = ?", (run_id,))
    if not runs:
        return dumps({"error": f"run_id '{run_id}' 없음"})
    run = runs[0]

    steps = query(
        "SELECT step_order, step_name, step_group FROM recipe_steps"
        " WHERE recipe_id = ? ORDER BY step_order", (run["recipe_id"],))

    # item 단위 전체 요약 + zone 간 편차 (zone별 평균의 max-min)
    spas = query(
        """WITH zone_means AS (
             SELECT item, zone, AVG(value) zmean
             FROM spas WHERE run_id = ? GROUP BY item, zone
           )
           SELECT s.item,
                  ROUND(AVG(s.value), 3)  mean,
                  ROUND(SQRT(AVG(s.value*s.value) - AVG(s.value)*AVG(s.value)), 3) std,
                  ROUND(MIN(s.value), 3)  min,
                  ROUND(MAX(s.value), 3)  max,
                  ROUND((SELECT MAX(zmean) - MIN(zmean) FROM zone_means z
                         WHERE z.item = s.item), 3) zone_spread
           FROM spas s WHERE s.run_id = ?
           GROUP BY s.item ORDER BY s.item""", (run_id, run_id))

    flags = [f"{field}={run[field]}: {msg}"
             for field, cond, msg in FLAG_RULES if cond(run[field])]

    return dumps({
        "run_id": run_id,
        "incoming": {k: run[k] for k in (
            "recipe_id", "ppid", "eqp_id", "chamber_id", "prev_mold_recipe_id",
            "product_code", "mask_type", "run_date", "incoming_cd_mean",
            "incoming_cd_sigma", "film_thickness_in", "chamber_cum_wafer",
            "days_since_pm", "esc_temp_offset")},
        "recipe_steps": [f'{s["step_order"]}.{s["step_name"]} ({s["step_group"]})'
                         for s in steps],
        "spas_by_item": spas,
        "flags": flags or ["특이사항 없음"],
    })
