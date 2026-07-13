---
name: recipe-recommendation
description: 계측 목표(target 값 또는 균일도)에 맞는 recipe를 추천하고 근거 보고서를 작성해야 할 때 사용한다. 단순 데이터 조회가 아니라 "추천해줘", "어떤 recipe가 좋아?" 류의 요청에 해당한다.
---

# recipe-recommendation

## Overview

계측 성적 기반으로 후보 recipe를 선정하고, incoming 조건 적합성을 검증한 뒤,
파라미터 차이 분석까지 포함한 추천 보고서를 작성하는 workflow.

## Instructions

### 1. 요구사항 정리

사용자 요청에서 다음을 확정한다. 불명확하면 get_metadata로 가능한 값을 확인:
- 목표 계측 item과 기준 (target 값? 균일도?)
- 적용 조건: 장비/챔버/PPID/이전 mold recipe/제품 등

### 2. 후보 run 선정

- rank_runs_by_item으로 목표 기준 상위 run 5~10개를 뽑는다.
- 같은 recipe가 여러 run에서 반복적으로 상위에 있으면 강한 신호다 (재현성).
  단일 run만 좋은 recipe는 chamber 상태 운일 가능성을 의심한다.

### 3. incoming 조건 검증

각 후보 run에 대해 get_incoming_info로 확인한다:
- 요청 조건(장비/챔버/mold recipe)과 일치하는가?
- chamber_cum_wafer, days_since_pm이 극단값은 아닌가 (PM 직후/직전 성적은 왜곡 가능)
- incoming_cd_mean이 적용 대상 lot과 비슷한 수준인가

### 4. 후보 간 차이 분석

- 최종 후보 recipe가 2개 이상이면 compare_recipes로 파라미터 차이를 분석한다.
- 계측 차이의 원인이 될 만한 파라미터(main etch의 power/gas/time)를 짚는다.
- 필요하면 spas-analyst subagent에 후보 run들의 상세 계측 비교를 위임한다.

### 5. 추천 보고서 작성

아래 형식으로 답하고, 사용자가 파일 저장을 원하면 write_file로
`reports/<주제>-<날짜>.md`에 저장한다:

```
## 추천 recipe: <recipe_id>

### 근거
| run | 계측 성적 (mean/std) | 장비/챔버 | incoming 특이사항 |

### 차선 후보와의 비교
(compare_recipes 결과 요약 — 핵심 파라미터 차이)

### 주의사항
(chamber 상태 차이, incoming 조건 불일치, 데이터 부족 등)
```

## Important

- 계측 근거 없이 추천하지 않는다. 조건에 맞는 run이 없으면 없다고 말하고,
  조건을 완화한 대안(예: 다른 챔버의 동일 recipe 성적)을 제시한다.
- 메트릭 정의는 전용 tool의 것을 따른다 (uniformity=표준편차, diff=상대 %).
