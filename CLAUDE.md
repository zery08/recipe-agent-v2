# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

반도체 etch 공정 recipe 추천 agentic AI. LangChain `deepagents`(`create_deep_agent`) 기반이며, 모델은 OpenRouter의 GLM-5.2(`z-ai/glm-5.2`)를 자체 서브클래스 `openrouter.py:ChatOpenRouter`(ChatOpenAI 상속)로 연결한다 — 일반 `ChatOpenAI`는 OpenRouter의 `reasoning` 필드를 변환 중 버리므로, 비스트리밍/스트리밍 두 private 변환 메서드를 후킹해 `additional_kwargs["reasoning_content"]`로 보존한다 (langchain-openai 업그레이드 시 동작 확인 필요). reasoning은 기본 활성화이며 `RECIPE_AGENT_REASONING=0`으로 끈다. uv로 관리하는 src-layout Python 패키지.

## Commands

```bash
uv sync                                  # 의존성 설치
uv run python scripts/generate_db.py     # mock DB 생성 (data/etch_recipes.db, 결정적 seed=42)
uv run recipe-agent                      # 대화형 CLI (.env에 OPENROUTER_API_KEY 필요)
```

- 테스트 스위트는 아직 없음. tool 검증은 `uv run python -c "from recipe_agent import tools; ..."`처럼 tool 함수를 직접 호출하면 됨 (LLM/API key 불필요).
- agent 그래프 빌드 자체는 dummy key로 확인 가능: `OPENROUTER_API_KEY=x uv run python -c "from recipe_agent.agent import build_agent; build_agent()"`.

## Architecture

레이어는 단방향: `db.py` → `tools.py` → `agent.py` → `main.py`.

- `src/recipe_agent/db.py` — SQLite를 **읽기 전용**(`mode=ro`)으로 연다. DB 경로는 `RECIPE_AGENT_DB` 환경변수로 교체 가능 (실데이터 연결 지점).
- `src/recipe_agent/tools/` — agent가 호출하는 tool 패키지 (도메인별 모듈: metadata/runs/recipes/spas/experiments/sql + 공용 `common.py`). 모든 tool은 `@tool(parse_docstring=True)`로 정의하므로 docstring은 Google style(`Args:` 섹션) 필수이며, 요약부가 tool description, `Args:`가 인자별 스키마 설명이 된다. `__init__.py`가 패키지 내 모든 모듈에서 `BaseTool` 인스턴스를 자동 수집해 `ALL_TOOLS`를 만들므로, 새 tool은 아무 모듈(새 파일도 가능)에 데코레이터만 붙이면 자동 등록된다 — import/등록 코드 불필요. 모든 tool은 JSON 문자열을 반환하고, LLM 컨텍스트 절약을 위해 raw dump 대신 필터/집계 결과만 돌려주는 것이 원칙. 직접 테스트할 때는 데코레이터 때문에 `tools.get_metadata()`가 아니라 `tools.get_metadata.invoke({})` 형태로 호출해야 한다.
  - **tool 설계 원칙** (2026-07 full vs `run_sql`-only 비교 실험으로 확정): 메트릭/정렬/집계 정의가 들어가는 분석은 전용 tool로 고정하고, `run_sql`은 일회성 탐색용 escape hatch로만 둔다. 근거: `run_sql`-only 구성도 단순 질문은 정답을 냈지만, "가장 크게 차이나는 파라미터" 같은 질문에서 메트릭 해석(절대값 vs 상대 %)이 실행마다 흔들려 추천 재현성이 깨졌고, 복잡한 질문에서 3배 느렸다(tool call 7회 vs 3회). 따라서 `compare_recipes`(상대 % diff)·`rank_runs_by_item`(표준편차 균일도)은 제거 금지.
- `config/agents.yaml` — main agent와 subagent 정의(deepagents의 content-builder-agent 예제 스타일). system_prompt, tool 목록(`all` 또는 tool 이름 배열), 모델 override가 여기 있다. **agent의 프롬프트/tool 구성 변경은 코드가 아니라 이 파일을 수정할 것.** main 모델은 `RECIPE_AGENT_MODEL` 환경변수가 yaml `model:`보다 우선한다.
- `config/models.yaml` — 모델 프리셋(model id, base_url, api_key, params). 설정 디렉토리는 `RECIPE_AGENT_CONFIG_DIR` 환경변수로 교체 가능(배포 시 마운트 지점). OmegaConf로 로드하므로 api_key는 `${oc.env:VAR}`로 env에서 치환된다 — **키를 yaml에 직접 쓰지 말 것.** `params`는 `ChatOpenRouter`(=ChatOpenAI) 생성자 kwargs로 그대로 전달된다(temperature, reasoning, extra_body 등). agents.yaml/`RECIPE_AGENT_MODEL`에서 프리셋 이름으로 참조하고, 미등록 이름은 OpenRouter 모델 id로 fallback한다. agent별 파라미터 튜닝은 agents.yaml의 `model_params:`(프리셋 params 위에 deep merge). 우선순위: 프리셋 params < `model_params` < `RECIPE_AGENT_REASONING` env.
- `src/recipe_agent/agent.py` — agents.yaml을 읽어 `create_deep_agent`로 wiring하는 로더. tool 이름 해석은 `TOOL_REGISTRY`(ALL_TOOLS 기반)로 하며, 없는 이름이면 빌드 시점에 KeyError.
- `workspace/skills/<name>/SKILL.md` — skill 정의 (YAML frontmatter의 name/description + workflow 본문). agents.yaml의 `main.skills`에 workspace 기준 상대 경로로 등록한다. skills를 쓰면 agent의 파일 tool(ls/read_file/write_file)이 실제 디스크를 향하므로 backend root를 `workspace/`로 격리하고 `virtual_mode=True`로 경로 이탈을 막았다 — **backend root를 프로젝트 루트로 바꾸지 말 것** (agent가 소스를 덮어쓸 수 있음). symlink는 virtual_mode가 실경로로 해석해 거부하므로 skills는 workspace/ 안에 실디렉토리로 둔다.
- `src/recipe_agent/main.py` — `InMemorySaver` checkpointer + `thread_id`로 multi-turn을 유지하는 REPL. deepagents의 `stream_events(version="v3")` + `interleave("messages", "subagents")`로 메인 agent와 subagent의 reasoning/tool call/응답을 함께 출력한다. v3의 messages 항목은 `ChatModelStream` 핸들이라 projection(`item.text`)을 소비해야 `output_message`가 채워진다는 점에 주의 (v3는 아직 experimental — langgraph 업그레이드 시 확인).

## Data model (mock)

`scripts/generate_db.py`가 전체 스키마와 도메인 정의(step 변형 이름, 파라미터 50개, SPAS item 20개)를 가진 단일 소스다. 핵심 설계:

- **step 이름은 가변** — 같은 step이 recipe마다 `ME1`/`MAIN_ETCH`/`M/E1` 등으로 다르게 표기됨. 검색·조인은 항상 정규화 컬럼 `recipe_steps.step_group`으로 할 것.
- step 파라미터는 EAV 구조(`step_params`), incoming 정보(~20필드)는 `runs`의 컬럼, 계측은 `spas`(run × zone × word_line × item, 200k rows).
- mock 데이터에는 main etch 파라미터(bias power, GAS_O2, step time, pressure)와 계측값(CD 계열, DEPTH, CD_UNIFORMITY) 간 의도적 상관관계가 주입되어 있음 (`recipe_signals()` 참고) — 추천 시나리오가 실제로 동작하는지 검증하는 근거.

## Conventions

- agent 응답 및 system prompt는 한국어, 도메인 용어(recipe, step, SPAS, incoming)는 영문 유지.
- 스키마를 바꾸면 `generate_db.py`의 `SCHEMA`와 CLAUDE.md/README의 데이터 모델 설명을 함께 갱신할 것.
