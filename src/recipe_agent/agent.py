"""Etch recipe 추천 deep agent.

agent 정의(main + subagents)는 프로젝트 루트의 agents.yaml에 있고,
이 모듈은 그것을 읽어 create_deep_agent로 wiring하는 로더다.
(deepagents의 content-builder-agent 예제 스타일)
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from dotenv import load_dotenv
from omegaconf import OmegaConf
from omegaconf.errors import InterpolationResolutionError

from .openrouter import ChatOpenRouter
from .paths import APP_ROOT, CONFIG_DIR, WORKSPACE_DIR
from .tools import ALL_TOOLS

load_dotenv(APP_ROOT / ".env")

AGENTS_YAML = CONFIG_DIR / "agents.yaml"
MODELS_YAML = CONFIG_DIR / "models.yaml"

TOOL_REGISTRY = {t.name: t for t in ALL_TOOLS}


def load_models_config(config_path: Path = MODELS_YAML) -> dict:
    """models.yaml을 로드한다. ${oc.env:VAR}는 이 시점에 환경변수로 치환된다."""
    try:
        return OmegaConf.to_container(OmegaConf.load(config_path), resolve=True)
    except InterpolationResolutionError as e:
        raise RuntimeError(
            f"models.yaml의 환경변수 치환 실패: {e}\n"
            ".env에 해당 변수를 설정하세요 (.env.example 참고)"
        ) from e


def build_model(model_name: str | None = None,
                param_overrides: dict | None = None) -> ChatOpenRouter:
    """models.yaml 프리셋 이름으로 모델을 생성한다.

    프리셋에 없는 이름이면 OpenRouter 모델 id로 간주해 기본 설정으로 호출한다.
    파라미터 우선순위: 프리셋 params < param_overrides(agents.yaml의 model_params)
    < RECIPE_AGENT_REASONING 환경변수(low|medium|high|0).
    """
    config = load_models_config()
    name = model_name or config.get("default")
    spec = (config.get("models") or {}).get(name)
    if spec is None:
        spec = {  # 프리셋 미등록 → OpenRouter 모델 id로 직접 호출
            "model": name,
            "api_key": os.environ.get("OPENROUTER_API_KEY"),
            "params": {"temperature": 0.1, "reasoning": {"effort": "high"}},
        }
    if not spec.get("api_key"):
        raise RuntimeError(".env에 OPENROUTER_API_KEY를 설정하세요 (.env.example 참고)")

    params = dict(spec.get("params") or {})
    if param_overrides:
        # 중첩 dict(reasoning 등)도 키 단위로 합쳐지도록 deep merge
        params = OmegaConf.to_container(
            OmegaConf.merge(OmegaConf.create(params), OmegaConf.create(param_overrides))
        )
    effort = os.environ.get("RECIPE_AGENT_REASONING", "").lower()
    if effort == "0":
        params.pop("reasoning", None)
    elif effort in ("low", "medium", "high"):
        params["reasoning"] = {"effort": effort}

    kwargs = {"model": spec["model"], "api_key": spec["api_key"], **params}
    if spec.get("base_url"):
        kwargs["base_url"] = spec["base_url"]
    return ChatOpenRouter(**kwargs)


def _resolve_tools(spec) -> list:
    """yaml의 tools 항목을 tool 객체 목록으로 변환한다. "all" 또는 이름 목록."""
    if spec is None or spec == "all":
        return ALL_TOOLS
    unknown = [name for name in spec if name not in TOOL_REGISTRY]
    if unknown:
        raise KeyError(f"agents.yaml에 없는 tool 이름: {unknown} "
                       f"(사용 가능: {sorted(TOOL_REGISTRY)})")
    return [TOOL_REGISTRY[name] for name in spec]


def load_config(config_path: Path = AGENTS_YAML) -> dict:
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_agent(checkpointer=None, config_path: Path = AGENTS_YAML):
    config = load_config(config_path)
    main = config["main"]

    subagents = []
    for name, spec in (config.get("subagents") or {}).items():
        subagent = {
            "name": name,
            "description": spec["description"],
            "system_prompt": spec["system_prompt"],
            "tools": _resolve_tools(spec.get("tools")),
        }
        if "model" in spec or "model_params" in spec:
            subagent["model"] = build_model(spec.get("model"), spec.get("model_params"))
        subagents.append(subagent)

    # skills를 쓰면 파일 tool(ls/read_file/write_file)이 실제 디스크를 향하므로
    # backend root를 workspace/로 격리한다 (소스 코드 오염 방지).
    # skill 경로는 workspace/ 기준 상대 경로다 (virtual_mode라 root 밖 접근 불가).
    extra: dict = {}
    if main.get("skills"):
        workspace = WORKSPACE_DIR
        workspace.mkdir(parents=True, exist_ok=True)
        extra["skills"] = [f"./{s.strip('./')}/" for s in main["skills"]]
        extra["backend"] = FilesystemBackend(root_dir=workspace, virtual_mode=True)

    # main 모델은 RECIPE_AGENT_MODEL 환경변수가 yaml보다 우선한다
    model_name = os.environ.get("RECIPE_AGENT_MODEL") or main.get("model")
    return create_deep_agent(
        model=build_model(model_name, main.get("model_params")),
        tools=_resolve_tools(main.get("tools")),
        system_prompt=main["system_prompt"],
        subagents=subagents,
        checkpointer=checkpointer,
        name=main.get("name", "etch-recipe-agent"),
        **extra,
    )
