"""`recipe-agent init` — 작업 디렉토리 부트스트랩.

uv tool 설치본이 현재 디렉토리에서 동작하도록 패키지에 동봉된 기본 설정을
복사하고 mock DB를 생성한다 (기존 파일은 덮어쓰지 않는다):
    ./config/agents.yaml, models.yaml
    ./workspace/skills/...
    ./data/etch_recipes.db
    ./.env  (.env.example 수준의 골격)
"""

from __future__ import annotations

import shutil
from pathlib import Path

from .paths import APP_ROOT, CONFIG_DIR, WORKSPACE_DIR, db_path, packaged_defaults

ENV_TEMPLATE = """\
# OpenRouter API key (https://openrouter.ai/keys)
OPENROUTER_API_KEY=sk-or-...
"""


def _copy_tree(src: Path, dst: Path) -> bool:
    if dst.exists():
        return False
    shutil.copytree(src, dst)
    return True


def run_init() -> None:
    defaults = packaged_defaults()
    if defaults is None:
        # 개발 체크아웃: config/workspace가 이미 레포에 있으므로 복사 불필요
        defaults_config = APP_ROOT / "config"
        defaults_skills = APP_ROOT / "workspace" / "skills"
    else:
        defaults_config = defaults / "config"
        defaults_skills = defaults / "skills"

    made = []
    if defaults_config != CONFIG_DIR and _copy_tree(defaults_config, CONFIG_DIR):
        made.append(str(CONFIG_DIR))
    skills_dst = WORKSPACE_DIR / "skills"
    if defaults_skills != skills_dst and _copy_tree(defaults_skills, skills_dst):
        made.append(str(skills_dst))

    env_file = APP_ROOT / ".env"
    if not env_file.exists():
        env_file.write_text(ENV_TEMPLATE, encoding="utf-8")
        made.append(f"{env_file} (OPENROUTER_API_KEY를 채우세요)")

    path = db_path()
    if not path.exists():
        from .mockdb import generate

        path.parent.mkdir(parents=True, exist_ok=True)
        generate(path)
        made.append(f"{path} (mock 데이터)")

    if made:
        print("생성됨:")
        for m in made:
            print(f"  - {m}")
    else:
        print("이미 초기화되어 있습니다.")
    print("\n다음: .env에 OPENROUTER_API_KEY 설정 후 `recipe-agent` 실행")
