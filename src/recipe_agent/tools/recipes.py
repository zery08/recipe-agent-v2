"""recipe 상세 / 비교 tool."""

from __future__ import annotations

from typing import Optional

from langchain.tools import tool

from ..db import query
from .common import dumps


@tool(parse_docstring=True)
def get_recipe_detail(recipe_id: str, step_group: Optional[str] = None,
                      param_names: Optional[list[str]] = None) -> str:
    """recipe의 step 구성과 step별 파라미터를 반환한다.

    파라미터가 step당 ~50개로 많으므로 step_group이나 param_names로 좁혀라.
    둘 다 없으면 step 목록만 반환하고 파라미터는 생략한다.

    Args:
        recipe_id: 조회할 recipe ID (예: 'HARC_RCP_001').
        step_group: 이 step의 파라미터만 반환. 정규화된 step 이름을 사용
            (예: 'MAIN_ETCH_1' — get_metadata의 step_groups 참고).
        param_names: 이 파라미터들만 반환 (예: ['SOURCE_POWER', 'GAS_O2']).
    """
    steps = query(
        "SELECT step_id, step_order, step_name, step_group FROM recipe_steps"
        " WHERE recipe_id = ? ORDER BY step_order", (recipe_id,))
    if not steps:
        return dumps({"error": f"recipe_id '{recipe_id}' 없음"})
    result = {"recipe_id": recipe_id, "steps": []}
    for s in steps:
        entry = {"step_order": s["step_order"], "step_name": s["step_name"],
                 "step_group": s["step_group"]}
        if step_group and s["step_group"] != step_group:
            result["steps"].append(entry)
            continue
        if step_group or param_names:
            sql = "SELECT param_name, param_value, unit FROM step_params WHERE step_id = ?"
            params: list = [s["step_id"]]
            if param_names:
                sql += f" AND param_name IN ({','.join('?' * len(param_names))})"
                params += param_names
            entry["params"] = {r["param_name"]: f'{r["param_value"]} {r["unit"]}'
                               for r in query(sql, tuple(params))}
        result["steps"].append(entry)
    return dumps(result)


@tool(parse_docstring=True)
def compare_recipes(recipe_id_a: str, recipe_id_b: str,
                    step_group: Optional[str] = None,
                    min_diff_pct: float = 5.0) -> str:
    """두 recipe의 파라미터를 step_group 기준으로 매칭해 차이를 반환한다.

    차이 메트릭은 상대 % 차이 (b-a)/max(|a|,|b|)로 고정되어 있다 (재현성 보장).
    step 구성 차이(한쪽에만 있는 step)도 함께 반환한다.

    Args:
        recipe_id_a: 비교 기준 recipe ID.
        recipe_id_b: 비교 대상 recipe ID.
        step_group: 이 step만 비교 (예: 'MAIN_ETCH_1'). 없으면 전체 step 비교.
        min_diff_pct: 이 % 이상 차이나는 파라미터만 반환.
    """
    def load(rid):
        rows = query(
            """SELECT s.step_group, p.param_name, p.param_value, p.unit
               FROM recipe_steps s JOIN step_params p ON p.step_id = s.step_id
               WHERE s.recipe_id = ?""" + (" AND s.step_group = ?" if step_group else ""),
            (rid, step_group) if step_group else (rid,))
        if not rows and not query("SELECT 1 FROM recipes WHERE recipe_id = ?", (rid,)):
            return None
        return {(r["step_group"], r["param_name"]): (r["param_value"], r["unit"]) for r in rows}

    a, b = load(recipe_id_a), load(recipe_id_b)
    if a is None or b is None:
        return dumps({"error": "존재하지 않는 recipe_id가 있음"})
    diffs = []
    for key in sorted(a.keys() & b.keys()):
        va, vb = a[key][0], b[key][0]
        base = max(abs(va), abs(vb), 1e-9)
        if abs(va - vb) / base * 100 >= min_diff_pct:
            diffs.append({"step_group": key[0], "param": key[1],
                          "a": va, "b": vb, "unit": a[key][1],
                          "diff_pct": round((vb - va) / base * 100, 1)})
    only_a = sorted({k[0] for k in a.keys() - b.keys()})
    only_b = sorted({k[0] for k in b.keys() - a.keys()})
    return dumps({"recipe_a": recipe_id_a, "recipe_b": recipe_id_b,
                  "steps_only_in_a": only_a, "steps_only_in_b": only_b,
                  "param_diffs": diffs[:80], "diff_count": len(diffs)})
