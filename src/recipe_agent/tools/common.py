"""tool 모듈 공용 헬퍼."""

from __future__ import annotations

import json


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
