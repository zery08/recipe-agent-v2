"""Deep agent가 호출하는 DB 조회 tool 패키지.

모듈 구성 (도메인별):
    metadata.py    - DB 메타데이터
    runs.py        - run 검색 / incoming 조회
    recipes.py     - recipe 상세 / 비교
    spas.py        - SPAS 계측 요약 / 프로파일 / 랭킹
    experiments.py - 실험(run) 단위 결과 요약 보고
    sql.py         - 읽기 전용 SQL escape hatch

규칙:
- 모든 tool은 @tool(parse_docstring=True)로 정의한다. docstring은 Google style
  (요약부 = tool description, Args: = 인자별 스키마 설명).
- 모든 tool은 JSON 문자열을 반환하고, raw dump 대신 필터/집계 결과만 돌려준다.
- 이 패키지 안의 아무 모듈에나 tool을 추가하면 아래 로직이 자동 수집한다.
  (새 모듈을 만들어도 됨 — import나 등록 코드 불필요)
"""

from __future__ import annotations

import importlib
import pkgutil

from langchain_core.tools import BaseTool

ALL_TOOLS: list[BaseTool] = []

for _mod_info in pkgutil.iter_modules(__path__):
    _mod = importlib.import_module(f"{__name__}.{_mod_info.name}")
    for _obj in vars(_mod).values():
        if isinstance(_obj, BaseTool) and _obj.name not in {t.name for t in ALL_TOOLS}:
            ALL_TOOLS.append(_obj)
            globals()[_obj.name] = _obj  # from recipe_agent.tools import get_metadata 지원

ALL_TOOLS.sort(key=lambda t: t.name)
