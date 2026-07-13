# recipe-agent

반도체 etch 공정 recipe 데이터를 기반으로 recipe를 추천하는 agentic AI.
[deepagents](https://docs.langchain.com/oss/python/deepagents) + OpenRouter 사용.

## 설치 (uv tool)

```bash
uv tool install git+https://github.com/zery08/recipe-agent-v2.git

mkdir my-workdir && cd my-workdir
recipe-agent init     # ./config, ./workspace/skills, ./data(mock DB), ./.env 생성
# .env에 OPENROUTER_API_KEY 입력
recipe-agent          # 대화형 CLI
```

작업 디렉토리의 `config/`, `workspace/skills/`를 수정하면 재설치 없이 반영된다.
업데이트는 `uv tool upgrade recipe-agent`.

## 개발 모드

```bash
uv sync
uv run python scripts/generate_db.py        # mock DB 생성
cp .env.example .env                        # OPENROUTER_API_KEY 입력
uv run recipe-agent
```

## CLI 지시어

| 지시어 | 동작 | 예 |
|---|---|---|
| `#<run/recipe>` | 데이터를 컨텍스트로 첨부 | `#RUN_0022 이 실험 분석해줘` |
| `@<subagent>` | 해당 subagent에 위임 | `@spas-analyst 시켜서 비교해줘` |
| `!<tool>` | 해당 tool 사용 지시 | `!rank_runs_by_item DEPTH 5200` |

입력 중 `@`/`#`/`!`를 치면 후보 자동완성이 뜬다.

## 구조

```
config/
  agents.yaml               # main + subagent 정의 (system prompt, tools, model)
  models.yaml               # 모델 프리셋 (id, base_url, params — api_key는 ${oc.env:...})
workspace/skills/           # skill 정의 (SKILL.md)
src/recipe_agent/
  paths.py                  # dev/설치본 경로 해석 (env override 지원)
  db.py                     # 읽기 전용 SQLite 연결 헬퍼
  tools/                    # DB 조회 tool 패키지 (@tool, 자동 수집)
  openrouter.py             # ChatOpenAI 서브클래스 (OpenRouter reasoning 보존)
  agent.py                  # config/agents.yaml → create_deep_agent 로더
  main.py                   # 대화형 CLI (rich, v3 event streaming, init 명령)
  mockdb.py                 # mock 데이터 생성기
data/etch_recipes.db        # 생성된 DB (git 미포함)
```

## 데이터 모델

| 테이블 | 내용 |
|---|---|
| `recipes` | recipe 마스터 (25개) |
| `recipe_steps` | recipe별 step 8~10개. 이름 표기는 가변(`ME1`/`MAIN_ETCH`...), `step_group`으로 정규화 |
| `step_params` | step당 파라미터 ~50개 (gas, power, RF, pressure, time, temp 등) — EAV 구조 |
| `runs` | 실험 100건. incoming 정보 ~20컬럼 (ppid, eqp/chamber, 이전 mold recipe, incoming CD 등) |
| `spas` | 계측: run × zone(C,T1~T4) × word line(20개) × item(20개, MIN_CD_IH 등) |

mock 데이터에는 main etch 파라미터(bias power, O2, time 등)와 계측값(CD, DEPTH,
uniformity) 사이에 의도적인 상관관계가 들어 있어 추천 시나리오 테스트가 가능하다.

## 설정

| 항목 | 위치 | override |
|---|---|---|
| agent 구성 (프롬프트/tools/subagent) | `config/agents.yaml` | `RECIPE_AGENT_CONFIG_DIR` |
| 모델 프리셋 | `config/models.yaml` | `RECIPE_AGENT_MODEL` (임시) |
| DB 경로 | `data/etch_recipes.db` | `RECIPE_AGENT_DB` (실데이터 연결 지점) |
| skill/보고서 작업 공간 | `workspace/` | `RECIPE_AGENT_WORKSPACE` |

## 예시 질문

- ETCH01 CHA 챔버에서 MIN_CD_IH 균일도가 가장 좋은 recipe 추천해줘
- `#RUN_0022` 이 실험 왜 이렇게 나왔는지 분석해줘
- `#RUN_0001` `#RUN_0045` 비교를 `@spas-analyst` 시켜줘
- recipe-recommendation skill 사용해서 ETCH03에서 MIN_HTH 균일도 좋은 recipe 추천해줘
