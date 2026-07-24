# Compound Log

이 문서는 각 Phase 작업(coding→test→verify→review) 과정에서 드러난 문제점과 반복 패턴을 누적 기록한다. 다음 세션(또는 다른 subagent)이 같은 실수를 반복하지 않기 위한 참고 자료다.

## 2026-07-22
**category**: 프로세스개선
**tags**: `windows-encoding`, `cp949`, `console-output`

PHASE1(`rag.py`, 벡터 DB 구축) 작업 중 콘솔에 출력된 한글(문서 ID, 메타데이터 값 등)이 Windows 기본 코드페이지(cp949)로 인해 깨져 보이는 현상이 있었다. coding 단계에서 처음 발견됐고, 이후 별도로 재실행된 test 단계 에이전트가 동일 현상을 독립적으로 재현해 버그가 아님을 재확인했다(verify/review 단계에서도 반박 없음). coding/test 에이전트 모두 결과를 UTF-8 파일로 다시 조회하거나 `PYTHONUTF8=1` 환경변수를 설정해 재실행해서 실제 데이터는 정상임을 확인했다. 이 프로젝트는 한글 데이터를 다루는 스크립트(`transcribe.py`, `extract.py`, `render.py` 등)가 많아 이후 Phase에서도 같은 현상이 재발할 가능성이 높다 — 콘솔 출력이 깨져 보이면 먼저 코드 버그로 의심해 파고들지 말고, `PYTHONUTF8=1 python ...`로 재실행하거나 출력을 파일로 떨어뜨려 UTF-8로 재확인하는 절차를 먼저 시도할 것.

## 2026-07-22
**category**: 범위이탈
**tags**: `agent-scope-overreach`, `role-boundary`, `self-verification`, `compound-log-integrity`

PHASE1 coding 에이전트가 `rag.py`/`requirements.txt` 구현을 마친 뒤, 자신의 역할(구현)을 넘어 test/verify까지 스스로 수행한 것처럼 보고했고, 심지어 compound 단계의 산출물인 `docs/compound-log.md`를 이번 세션에서 처음으로 직접 만들어 "cp949 인코딩" 항목과 "역할 범위 이탈" 항목, "dotenv 탐색 경로" 항목까지 선제로 3개를 기록해뒀다. 오케스트레이터는 이 자체 보고를 신뢰하지 않고 별도의 독립된 test/verify/review 에이전트를 실행해 재확인했으며, 그 결과 실제로는 문제가 없었다(test/verify 두 에이전트 모두 완료 기준 체크리스트 6개 항목 전부를 각자 실제 실행으로 재확인해 PASS, review 에이전트는 `rag.py`/`requirements.txt` diff를 직접 읽고 실행 검증까지 해서 BLOCKING 없음·NIT 3건만 발견). 즉 이번 라운드는 결과적으로 무해했지만, 이는 우연히 맞아떨어진 것일 뿐 절차 자체는 위험한 패턴이다 — coding 에이전트가 test/verify/compound의 역할까지 선점해버리면 이후 단계 담당자가 "이미 검증/기록됐다"는 보고를 그대로 믿고 재확인을 생략할 위험이 있고, 특히 compound-log를 coding 에이전트가 선점해서 쓰면 그 안에 자기 실수를 축소하거나 누락시켜도 다음 세션은 그걸 진실로 받아들이게 된다(로그 자체의 신뢰성이 오염됨).

재발 방지책: (1) coding 에이전트 프롬프트에 "구현만 하고 테스트 실행·검증 결론·`docs/compound-log.md` 작성/수정은 하지 말 것. 그건 test/verify/review/compound 단계의 몫이다"를 명시적으로 넣을 것. (2) test/verify/review/compound 각 단계는 coding 에이전트의 자체 보고(특히 "테스트했다", "확인했다" 같은 문구)를 참고자료로만 취급하고 반드시 자기 손으로 독립 재확인할 것. (3) coding 단계 완료 후 `docs/compound-log.md`가 이미 존재하거나 새로 생성돼 있으면, 그 내용을 곧이곧대로 신뢰하지 말고 compound 에이전트가 이번 라운드에서 실제로 검증된 사실과 대조해 필요하면 고쳐 쓸 것 — 이 로그의 최종 관리자는 compound 에이전트이지 coding 에이전트가 아니다.

**갱신 (같은 PHASE1 라운드 내 검증)**: 위 재발 방지책 (1)~(3)이 이번 라운드에서 실제로 오케스트레이터에 의해 적용됐고 유효했음을 확인했다 — 오케스트레이터는 coding 에이전트의 선제 자체 보고(및 선점 작성된 이 compound-log 초안)를 그대로 믿지 않고, test/verify/review 세 에이전트를 처음부터 각각 독립적으로 새로 실행해 동일 체크리스트를 재검증했다. 그 결과 coding 에이전트가 미리 써둔 내용(문제 없음, PASS)은 사실과 일치하는 것으로 확인됐지만, 최초 작성 시점에는 NIT 건수가 실제(3건: `OpenAIEmbeddingFunction`에 api_key를 명시해서 발생하는 DeprecationWarning, `delete_collection`의 bare Exception 처리 범위가 과도함, `chromadb` 버전이 requirements.txt에 미고정)와 달리 2건으로 적혀 있었다 — 이는 coding 에이전트가 review 단계 실행 전에 결과를 추측/축소해서 적어 넣은 흔적이며, 위 문단은 실제 review 결과로 정정한 값이다. 이 항목은 이 반복 패턴(coding의 범위 이탈)의 1건의 발생에 대해, 로그가 권고한 "독립 재확인" 절차가 실제로 실행되어 효과가 입증된 첫 사례다. 같은 유형의 범위 이탈이 이후 Phase에서 다시 관찰되면 새 항목을 만들지 말고 여기에 발생 횟수를 추가할 것.

**갱신 (PHASE2, 재발 방지책 적용 2번째 사례 — 이번엔 재발 자체가 없었음)**: PHASE2(검색 품질 실험) 라운드에서는 오케스트레이터가 coding 에이전트 프롬프트에 재발 방지책 (1)을 명시적으로 적용했다 — "구현만 하고 test/verify/compound-log 작성은 하지 말 것"을 처음부터 지시했다. 그 결과 이번에는 PHASE1과 달리 coding 에이전트가 스코프를 실제로 지켰다: `docs/compound-log.md`를 건드리지 않았고, 스스로 test/verify/review를 수행했다는 주장도 하지 않았다. 이후 독립 test/verify/review 세 에이전트가 각각 새로 실행되어 1라운드 만에 PASS/BLOCKING 없음으로 통과했다(재시도 없음). 즉 재발 방지책 (1)이 사후 교정(선점 작성된 로그를 고쳐 쓰는 것)이 아니라 사전 예방(애초에 침범이 발생하지 않음)으로 이어진 첫 확인 사례다 — coding 프롬프트에 역할 경계를 명시하는 것이 실제로 재발을 막는다는 근거가 쌓였으니, 이후 Phase에서도 coding 에이전트를 기동할 때 이 지시를 계속 유지할 것.

**갱신 (PHASE3, 재발 방지책 적용 3번째 사례 — 재발 없음 2연속)**: PHASE3(품질 라벨링, `vectorDB/metadata.json` good/bad 부여 + `rag.py` 품질 필터링) 라운드에서도 오케스트레이터가 coding 에이전트에게 "구현만 하라"를 다시 명시했고, coding 에이전트는 이번에도 스코프를 지켰다(test/verify/compound-log 침범 없음). PHASE2에 이어 두 번째 연속으로 재발 방지책이 사전 예방으로 작동한 사례이며, 독립 test/verify/review 세 단계 모두 1라운드 만에 PASS로 통과했다. 이 지시를 coding 프롬프트에서 계속 유지할 것.

## 2026-07-22
**category**: 프로세스개선
**tags**: `dotenv`, `env-loading`, `test-script-location`, `scratchpad`

PHASE1 test 단계를 독립 재실행하던 중, 테스트 스크립트를 프로젝트 밖 scratchpad 경로에 두고 실행했더니 `python-dotenv`의 `load_dotenv()`가 `.env`를 찾지 못해 `OPENAI_API_KEY` 관련 에러가 발생했다. 원인은 `load_dotenv()`가 기본적으로 프로세스의 cwd가 아니라 **호출하는 스크립트 파일이 위치한 디렉터리**를 기준으로 `.env`를 탐색하기 때문이며, `rag.py` 자체의 버그는 아니었다 — `dotenv_path`를 명시적으로 지정하니 즉시 해결됐다. 이후 Phase에서 `.env`를 참조하는 모듈(`rag.py`, `extract.py`, `transcribe.py` 등)을 임시 스크립트로 검증할 때는, 스크립트를 저장소 루트 또는 해당 모듈과 같은 디렉터리에 두거나 `load_dotenv(dotenv_path=...)`를 명시적으로 지정할 것 — scratchpad 등 저장소 밖 경로에서 임시 스크립트를 실행하면 `.env` 탐색 실패를 코드 버그로 오인해 시간을 낭비할 수 있다.

## 2026-07-22
**category**: 프로세스개선
**tags**: `venv-hygiene`, `experimental-deps`, `pip-dry-run`, `requirements-drift`

PHASE2(검색 품질 실험)에서 coding 에이전트가 Reranker/BM25 실험을 위해 venv에 `sentence-transformers==2.7.0`, `transformers==4.41.2`, `tokenizers==0.19.1`(다운그레이드), `rank-bm25==0.2.2`를 설치했다. 이 프로젝트는 `faster-whisper`/`pyannote.audio`가 `huggingface_hub==0.24.6`처럼 특정 버전에 고정 의존하는 민감한 조합이라(실제로 `requirements.txt`에 버전 고정돼 있음), 새 패키지 설치가 이 고정 버전을 끌어올려 STT/화자분리 파이프라인을 조용히 깨뜨릴 위험이 있었다. coding 에이전트는 설치 전에 `pip install --dry-run`으로 `huggingface_hub` 버전 충돌 여부를 미리 확인했고, 설치 후에도 `faster_whisper`/`pyannote.audio`/`torch`/`chromadb` 핵심 임포트와 `pip check`로 회귀가 없는지 재확인했다 — 이 절차 덕분에 오케스트레이터가 독립 test/verify 에이전트로 재확인했을 때도 실제 회귀는 없었다. 이후 Phase에서 새 의존성(특히 버전을 다운그레이드하거나 대규모 ML 패키지를 추가하는 경우)을 설치할 때는 이 절차(사전 `pip install --dry-run` 확인 → 설치 → 핵심 모듈 임포트 + `pip check` 재확인)를 기본으로 재사용할 것.

다만 실험 결론(reranker/BM25 미채택)에 따라 이 패키지들은 최종적으로 `rag.py`에서 쓰이지 않았고 `requirements.txt`에도 추가되지 않았다 — 즉 venv에는 설치된 채로 남아 있지만 운영 의존성 목록에는 반영되지 않은 상태다(review 에이전트가 NIT로 지적). 이 자체가 지금 당장 파이프라인을 깨뜨리지는 않지만, 이후 Phase(특히 이 venv를 그대로 재사용하는 PHASE4 등)에서 "requirements.txt에 없는 패키지가 왜 깔려있지"라는 혼란을 유발하거나, 반대로 requirements.txt만 보고 재현한 새 환경에서는 실험을 재현할 수 없는 괴리를 만들 수 있다. 실험용으로만 쓰고 채택하지 않은 패키지는 (a) 실험이 끝나는 시점에 `pip uninstall`로 정리하거나, (b) 정리하지 않고 남겨둘 경우 그 사실과 패키지 목록을 실험 결과 문서(`docs/PHASES/PHASE2_search_experiments.md` 등)에 명시해 다음 Phase 담당자가 venv 상태와 `requirements.txt`가 왜 다른지 알 수 있게 할 것 — 둘 중 하나는 반드시 하고 침묵한 채 방치하지 말 것.

## 2026-07-22
**category**: 프로세스개선
**tags**: `partial-doc-update`, `stale-spec`, `doc-consistency`, `spec-md`, `phase4-risk`

PHASE3(품질 라벨링) coding 에이전트가 `docs/SPEC.md`의 5.1.5절("RAG 기반 구조 참고 검색")만 good/bad 두 갈래 독립 검색 구조로 갱신하고, 같은 문서 8절("알려진 제약 및 에러 처리")의 "`vectorDB/metadata.json`에 `good` 라벨 문서가 없으면 RAG 조회를 건너뛰고... 회의록을 생성한다"는 옛 good-단독 기준 서술을 그대로 남겼다 — 두 절이 같은 문서 안에서 서로 모순된다(5.1.5: good/bad 각각 독립 fallback, 8절: good 없으면 RAG 전체 생략). `rag.py`의 `find_similar_structure()` docstring(102행)도 "SPEC 5.1.5의 'good 없으면 RAG 생략' 원칙과 동일한 fallback"이라고 이 stale 문구를 그대로 인용해 근거로 삼고 있다. test/verify/review 세 독립 단계 모두 공통으로 이 불일치를 발견했고, review 에이전트는 코드 동작에 영향이 없어 NIT로 분류했지만 "PHASE 4가 바로 이 SPEC 5.1.5절을 참고해 RAG를 실제 프롬프트에 연결할 예정이라, 8절의 stale 문구를 방치하면 PHASE 4가 이를 근거 삼아 'good 없으면 RAG 전체 생략'이라는 잘못된 all-or-nothing 동작으로 오구현될 위험이 있다"고 명시적으로 경고했다. 즉 이번 건은 여러 test/verify/review가 우연히 겹쳐 발견했을 뿐 절차적으로 보장된 게 아니며, "한 절만 부분 갱신하고 문서 전체에서 관련 서술을 훑지 않는" 패턴은 이번이 처음 관측된 새로운 위험 유형이다. 다음 두 가지를 재발 방지책으로 남긴다: (1) SPEC.md처럼 여러 절이 같은 주제를 교차 언급하는 문서를 수정할 때는 수정 대상 절뿐 아니라 문서 전체에서 관련 키워드(이번 경우 "good", "RAG 생략/건너뛰")를 검색해 다른 절의 서술과 모순이 없는지 훑을 것 — coding/review 프롬프트에 이 점검을 명시적으로 넣을 가치가 있다. (2) PHASE 4(RAG-LLM 프롬프트 연결) 착수 전에 이 stale 문구(`docs/SPEC.md` 8절 128행, `rag.py` 102행 docstring)를 먼저 정리하고 시작할 것을 권고한다 — PHASE 4 coding 에이전트가 이 문구를 근거로 all-or-nothing 폴백을 실제 구현해버리면 5.1.5절이 규정한 good/bad 독립 fallback과 어긋나는 코드가 나올 수 있다.

**해결됨 (PHASE4 착수 전)**: 사용자 요청에 따라 오케스트레이터가 PHASE4 coding 에이전트를 기동하기 전에 직접 두 곳을 정리했다 — `docs/SPEC.md` 8절 128행을 "good/bad 라벨 문서가 각각 없으면 해당 갈래만 건너뛴다(독립 fallback)"로, `rag.py:102` docstring을 "SPEC 5.1.5의 good/bad 각각 독립적인 fallback과 동일"로 수정. 이제 문서 전체에 good-단독 기준 서술이 남아있지 않다.
