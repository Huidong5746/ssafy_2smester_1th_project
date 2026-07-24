---
description: Phase 번호 하나를 받아 docs/PHASES/PHASE{N}.md만 대상으로 coding→test→verify→review→compound 5개 에이전트를 순차 실행하는 동적 워크플로우 (test/verify/review 중 하나라도 FAIL 시 coding으로 되돌아가 수정 후 test 단계부터 재시도)
argument-hint: <phase-number>
---

# phase-harness

`$ARGUMENTS`로 Phase 번호(정수 하나, 예: `1`)를 받는다. **그 번호에 해당하는 `docs/PHASES/PHASE{N}.md` 하나만** 대상으로 개발을 진행한다 — 다른 Phase 문서는 참고하지 않고, 다른 Phase의 기능을 미리 구현하지도 않는다.

## 0. 사전 확인

1. `$ARGUMENTS`가 비어 있거나 정수가 아니면 진행하지 말고 사용자에게 Phase 번호를 물어본다.
2. `docs/PHASES/PHASE{N}.md`가 실제로 존재하는지 확인한다(Read/Glob). 없으면 임의로 내용을 지어내지 말고 사용자에게 알린다.
3. 이 문서의 "작업 내용"과 "완료 기준 체크리스트"를 읽고 파악한다.

## 1. 실행 순서 — 5개 에이전트, 순차 실행 (병렬 금지)

각 단계는 이전 단계 결과에 의존한다. `Agent` 도구를 **`run_in_background: false`**로 호출해 각 단계의 결과를 받은 뒤에만 다음 단계로 넘어간다. 각 서브에이전트는 이번 대화 맥락을 모르는 상태로 시작하므로, 프롬프트에 매번 `docs/PHASES/PHASE{N}.md`의 정확한 경로와 이번에 다룰 범위를 명시한다.

1. **coding** — `docs/PHASES/PHASE{N}.md`의 "작업 내용"을 구현하도록 지시한다. 다른 Phase 문서는 건드리지 말라고 명시한다.
2. **test** — 구현이 실제로 동작하는지 검증하도록 지시한다. 이 프로젝트는 브라우저 UI가 없는 CLI 배치 파이프라인이므로, test 에이전트의 기본 절차(Playwright/스크린샷)가 대상과 맞지 않으면 "관련 함수·CLI 명령을 직접 실행해 결과를 확인하는 방식"으로 대체하라고 프롬프트에 명시한다. test 에이전트가 자체적으로 고치지 못하고 실패로 보고한 항목이 있으면 그것도 아래 2절의 재시도 트리거에 포함시킨다(테스트 결과를 그대로 통과 처리하지 않는다).
3. **verify** — 검증 대상을 이번에 지정된 Phase 하나로 고정한다(다른 Phase는 검증 대상이 아님을 명시). `docs/PHASES/PHASE{N}.md`의 완료 기준 체크리스트를 항목별로 재확인해 PASS/FAIL을 받는다.
4. **review** — 이번 coding 단계에서 변경된 코드(diff)만 대상으로 버그/로직 오류를 점검한다.
5. **compound** — 이번 Phase 진행 중 새로 드러났거나 반복된 문제를 `docs/compound-log.md`에 기록한다.

## 2. 동적 재시도 (Dynamic 부분)

- **트리거**: 2단계(test)에 실패 항목이 하나라도 있거나, 3단계(verify)가 **FAIL**이거나, 4단계(review)에서 **[BLOCKING]** 항목이 하나라도 나오면 재시도를 시작한다 — test/verify/review 셋 중 어디서 실패가 나오든 동일하게 취급한다.
- **재시도 절차**: 실패 내용(어떤 테스트 항목이 왜 실패했는지 / 어떤 체크리스트가 왜 FAIL인지 / 어떤 BLOCKING 이슈인지)을 **coding** 에이전트에 전달해 해당 문제만 고치게 한다. 코드 수정이 끝나면 **test 단계부터 다시** 실행한다(test → verify → review 전체를 재수행 — 이전 라운드에서 통과했던 항목도 다시 확인해 회귀가 없는지 본다).
- 이 재시도 루프는 최대 3회까지 허용한다. 3회를 넘겨도 test 전항목 통과 + verify PASS + review BLOCKING 없음 상태에 도달하지 못하면 루프를 멈추고, 남은 문제를 있는 그대로 사용자에게 보고한다(체크리스트를 임의로 축소하거나 우회하지 않는다).
- test 전항목 통과, verify PASS, review BLOCKING 없음 — 이 세 조건이 **같은 라운드에서 동시에** 충족될 때만 **compound**로 넘어간다. compound는 재시도 횟수와 무관하게 마지막에 정확히 한 번만 실행한다.

## 3. 최종 보고

사용자에게 다음을 보고한다:
- 대상 Phase 번호와 제목
- coding/test/verify/review 각 단계 결과 요약
- 재시도가 발생했는지, 몇 회였는지, 무엇 때문이었는지
- compound가 `docs/compound-log.md`에 새로 기록하거나 갱신한 내용
