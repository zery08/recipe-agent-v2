"""실행 환경(개발 체크아웃 vs uv tool 설치본)에 따른 경로 해석.

- 개발 체크아웃: 프로젝트 루트(pyproject.toml 위치) 기준으로 config/, workspace/,
  data/를 찾는다.
- 설치본(uv tool 등): 현재 작업 디렉토리 기준. `recipe-agent init`으로
  패키지에 동봉된 기본 config/skills를 복사하고 mock DB를 생성해 시작한다.
- 각 경로는 환경변수로 개별 override 가능:
  RECIPE_AGENT_CONFIG_DIR / RECIPE_AGENT_WORKSPACE / RECIPE_AGENT_DB
"""

from __future__ import annotations

import os
from pathlib import Path


def _dev_root() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").exists() else None


APP_ROOT: Path = _dev_root() or Path.cwd()

CONFIG_DIR = Path(os.environ.get("RECIPE_AGENT_CONFIG_DIR", APP_ROOT / "config"))
WORKSPACE_DIR = Path(os.environ.get("RECIPE_AGENT_WORKSPACE", APP_ROOT / "workspace"))


def db_path() -> Path:
    path = Path(os.environ.get("RECIPE_AGENT_DB", APP_ROOT / "data" / "etch_recipes.db"))
    if not path.is_absolute():
        path = APP_ROOT / path
    return path


def packaged_defaults() -> Path | None:
    """wheel에 동봉된 기본 config/skills 디렉토리 (개발 모드에서는 없음)."""
    defaults = Path(__file__).parent / "defaults"
    return defaults if defaults.exists() else None
