# SPEC: AI 회의록 자동 생성 파이프라인 기술 명세

## 1. 아키텍처 개요

프론트엔드/백엔드 분리나 데이터베이스가 없는 **단일 머신 배치 CLI 파이프라인**이다. 로컬 오디오 파일을 입력받아 아래 단계를 순차 실행하고, 결과를 로컬 파일로 저장한다.

```
오디오 파일(.wav/.m4a 등)
      │
      ▼
[1단계] STT + 화자분리   (transcribe.py)
      │  → output/transcript.json
      ▼
[1.5단계] 구조 참고 문서 검색 (RAG)   (rag.py)
      │  vectorDB/*.md + metadata.json → ChromaDB
      │  → 품질 "우수" 예시 문서 (또는 없음)
      ▼
[2단계] LLM 구조화 추출   (extract.py, schema.py)
      │  → output/minutes.json
      ▼
[3단계] 마크다운 렌더링   (render.py, template.md.j2)
      │  → output/minutes.md
      ▼
   최종 회의록 문서
```

외부 의존성은 Hugging Face(화자분리 모델 다운로드/인증), OpenAI API(LLM 추출 + 임베딩) 두 곳뿐이며, 상태는 저장되지 않고(stateless) 매 실행마다 로컬 파일 입출력만 발생한다. 다만 ChromaDB 컬렉션은 `vectorDB/` 코퍼스로부터 구축되는 로컬 인덱스로, 파이프라인 실행과 별개로 유지된다.

## 2. 기술 스택

| 구분 | 라이브러리/도구 | 버전 |
|---|---|---|
| STT | faster-whisper | 1.0.3 |
| 화자 분리 | pyannote.audio | 4.0.7 (모델: `pyannote/speaker-diarization-community-1`) |
| ML 런타임 | torch / torchaudio | 2.13.0 / 2.11.0 |
| LLM | OpenAI API (`openai`) | >=1.54.0, 모델 `gpt-5` |
| 임베딩 | OpenAI API (`openai`, 기존 패키지 재사용) | 모델 `text-embedding-3-small` |
| 벡터 DB | chromadb | - |
| 데이터 검증 | pydantic | >=2.6.0 |
| 템플릿 렌더링 | jinja2 | >=3.1.0 |
| 환경변수 관리 | python-dotenv | >=1.0.0 |
| 기타 | numpy(<2), scipy(<1.13), huggingface_hub 0.24.6, matplotlib, soundfile | - |

언어: Python (버전 미고정). 프레임워크/서버/DB 없음.

## 3. 모듈별 책임

| 파일 | 책임 |
|---|---|
| `main.py` | 파이프라인 오케스트레이션, CLI 진입점(`python main.py <오디오파일>`), 3개 산출물 저장, Windows에서 torch/numpy OpenMP 충돌 방지(`KMP_DUPLICATE_LIB_OK=TRUE`) |
| `transcribe.py` | STT 실행, 화자분리 실행, 두 결과를 발화 단위로 병합 |
| `rag.py` | `vectorDB/*.md` + 품질 메타데이터를 ChromaDB 컬렉션으로 인덱싱, 품질 라벨 필터링 + 임베딩 유사도로 구조 참고 예시 검색 |
| `schema.py` | 회의록 구조화 데이터의 Pydantic 스키마 정의 |
| `extract.py` | 전사 텍스트(+ RAG로 찾은 구조 참고 예시)를 OpenAI API(Structured Outputs)로 전달해 스키마에 맞는 구조화 데이터 생성 |
| `render.py` | 구조화 데이터를 Jinja2로 마크다운 문서로 렌더링 |
| `template.md.j2` | 최종 회의록의 고정 마크다운 템플릿("양식 통일"의 실체) |
| `meeting_minutes_template.md` | 목표 출력 양식을 사람이 읽을 수 있게 정리한 참고용 목업(코드 아님) |

## 4. 데이터 스키마 (`schema.py`, Pydantic)

- **TranscriptSegment**: `speaker`(str, 예: `SPEAKER_00`), `start`(float, 초), `end`(float, 초), `text`(str)
- **Decision**: `content`(결정된 내용), `timestamp`(근거 발화 시각, 예 `00:12:34`)
- **ActionItem**: `assignee`(Optional, 명시적 언급 없으면 반드시 `null`), `task`(할 일), `due_date`(Optional), `source_timestamp`(근거 시각)
- **Topic**: `title`, `summary`(2~3문장)
- **MeetingMinutes**(최종 출력 스키마): `title`, `summary`(3~5문장), `topics: list[Topic]`, `decisions: list[Decision]`, `action_items: list[ActionItem]`, `open_issues: list[str]`

이 스키마는 OpenAI Structured Outputs(`response_format=MeetingMinutes`)에 그대로 전달되어, 스키마를 벗어난 필드나 형식의 응답이 나오지 않도록 강제한다.

## 5. 파이프라인 상세

### 5.1 STT + 화자분리 (`transcribe.py`)
- `run_stt()`: faster-whisper로 전사. 언어는 `"ko"`로 고정, VAD 필터 사용. 모델 크기는 환경변수로 조절.
- `run_diarization()`: pyannote.audio 파이프라인 실행. `HF_TOKEN` 필요.
- `_ensure_wav()`: `.m4a` 등 비-wav 입력을 pyannote 호환을 위해 wav로 변환.
- `_find_speaker()` / `transcribe_with_speakers()`: 각 STT 세그먼트의 중간 시점(midpoint)을 화자분리 결과의 발화 구간과 매칭해 `TranscriptSegment` 리스트 생성.
- 출력: `output/transcript.json`.

### 5.1.5 RAG 기반 구조 참고 검색 (`rag.py`)
- **목적**: 콘텐츠(사실) 검색이 아니라 **구조(형식) 참고**. `vectorDB/`의 과거 회의록 중 품질 라벨이 부여된 문서를 찾아, 새 회의록 작성 시 "좋은 회의록(`good`)의 구조는 지향(따라가고)하고, 나쁜 회의록(`bad`)의 구조는 지양(피하고)"하는 대조(contrastive) 참고 예시로 LLM에게 제공한다. `bad` 라벨 문서도 실제 내용(고유명사·결정사항·수치 등)이 아니라 "이런 구조/전개 방식은 피하라"는 형식적 신호로만 사용하며, `good`과 동일하게 내용을 새 회의록에 반영하지 않는다.
- **코퍼스/메타데이터**: `vectorDB/*.md`는 과거 회의록 원문. 품질 라벨(`good`/`bad`)은 회의록 md 파일 자체에 섞지 않고 별도 메타데이터 파일 `vectorDB/metadata.json`(파일명 → 품질 라벨 매핑)으로 관리한다 — 회의 기록과 사후 품질 평가를 분리하기 위함. 라벨은 사람이 수동으로 부여하며 자동 평가는 하지 않는다.
- **청킹**: 문서(=회의 1건) 단위 그대로 1 chunk로 인덱싱한다. 참고 목적이 "형식 구조"이므로 문서를 조각내면 구조 파악이 어려워지고, 코퍼스 자체가 소규모(현재 2건)라 세분화 이득이 없다.
- **임베딩 모델**: OpenAI 임베딩 API(`text-embedding-3-small`).
- **검색 방식**: good/bad 두 갈래로 독립 검색한다. 각각 메타데이터 필터(`quality == "good"` 또는 `quality == "bad"`)를 적용한 뒤, 그중에서 새 회의 전사와의 임베딩 유사도로 top-k를 선정한다. 해당 라벨 문서가 하나도 없으면 그 갈래만 검색을 건너뛰고 예시 없이 진행한다(good/bad 각각 독립적인 fallback).
- **top-k**: 갈래별 기본 1~2건(프롬프트 길이 부담을 낮게 유지).
- **메타데이터 필터링**: 품질 라벨이 핵심 필터 축. 회의 유형/주제 등 다른 필터 축은 이번 범위가 아니며 향후 확장 대상이다.
- **Reranker**: 이번 범위에는 포함하지 않는다(9절 참고).
- **Context 길이**: 예시 문서가 현재 짧아(1~2페이지) 원문 그대로 주입 가능하다. 코퍼스가 커져 길이 부담이 생기면 절 단위 축약 등이 필요할 수 있으나 이번 범위는 아니다.
- **PHASE 2 실험**: 청킹/임베딩 모델/검색 방식(dense·BM25·hybrid)/top-k/Reranker/메타데이터 필터링 6개 축을 실험한 결과 위 설계가 이 코퍼스 규모(2건)에서 그대로 최선으로 확인되어 변경 없이 유지했다(Reranker·섹션 청킹 확장은 검토 후 미채택). 상세는 `docs/PHASES/PHASE2_search_experiments.md` 참고.
- **PHASE 3**: `vectorDB/metadata.json`에 `001_...md`=`good`, `002_...md`=`bad` 라벨을 부여하고, good 단독 필터였던 검색 로직을 good/bad 두 갈래 독립 검색으로 확장했다(`docs/PHASES/PHASE3.md` 참고). LLM 프롬프트에 대조 예시로 반영하는 것은 PHASE 4 범위.

### 5.2 LLM 구조화 추출 (`extract.py`)
- 전사 리스트를 `[HH:MM:SS] SPEAKER: text` 형식의 텍스트 블록으로 변환.
- `rag.py`가 찾은 구조 참고 예시가 있으면, 프롬프트에 별도 "구조 참고 예시" 블록으로 추가한다.
- OpenAI `chat.completions.parse(model="gpt-5", response_format=MeetingMinutes, ...)` 호출.
- 시스템 프롬프트 규칙: 실제로 합의된 내용만 `decisions`에 포함(그 외는 `open_issues`), `assignee`는 명시된 경우가 아니면 절대 추측 금지, 모든 결정/액션아이템은 근거 타임스탬프 필수, 전체 요약은 3~5문장, 화자 라벨은 실명으로 바꾸지 않고 그대로 유지, 내용 임의 생성(hallucination) 금지. RAG로 제공된 구조 참고 예시는 형식/구성 참고용일 뿐이며, 예시의 실제 내용(이름·결정·수치 등)을 새 회의록에 그대로 가져오지 않는다.
- 출력: `output/minutes.json`.

### 5.3 마크다운 렌더링 (`render.py` + `template.md.j2`)
- `MeetingMinutes` 객체와 원본 전사 로그를 Jinja2 템플릿에 주입.
- 산출물 구성: 제목, 날짜, 화자 수, 전체 요약, 번호가 매겨진 논의 주제, 결정사항 표, 액션아이템 표, 미해결 이슈 목록, 접이식(collapsible) 전체 발화 로그.
- 출력: `output/minutes.md` (최종 사용자 산출물).

## 6. 설정 및 환경변수 (`.env`)

| 변수 | 필수 여부 | 설명 |
|---|---|---|
| `HF_TOKEN` | 필수 | Hugging Face 토큰. `pyannote/speaker-diarization-community-1` 모델 페이지에서 라이선스 동의 필요 |
| `OPENAI_API_KEY` | 필수 | OpenAI API 키 (LLM 추출 + 임베딩 공용) |
| `DEVICE` | 선택 | 기본 `cpu`, GPU 있으면 `cuda`로 설정 |
| `COMPUTE_TYPE` | 선택 | 기본 `int8`(CPU), GPU면 `float16` 권장 |
| `STT_MODEL_SIZE` | 선택 | 기본 `large-v3-turbo` |
| `CHROMA_PERSIST_DIR` | 선택 | ChromaDB 퍼시스턴스 디렉터리, 기본값 `chroma_db/` |

## 7. 입출력 명세

- **입력**: CLI 인자 1개 — 오디오 파일 경로 (`python main.py path/to/audio.wav`).
- **출력** (모두 `output/` 폴더, 실행마다 갱신):
  - `transcript.json` — STT+화자분리 원본 (화자 라벨/타임스탬프/텍스트 배열)
  - `minutes.json` — LLM이 추출한 구조화 회의록 데이터 (`MeetingMinutes` 스키마)
  - `minutes.md` — 최종 마크다운 회의록 문서

## 8. 알려진 제약 및 에러 처리

- 전사 결과가 비어 있으면 경고 메시지를 출력하고 파이프라인을 중단한다(`main.py`).
- Windows 환경에서 torch/numpy가 각자 번들한 OpenMP 런타임 충돌로 죽는 문제를, `KMP_DUPLICATE_LIB_OK=TRUE` 환경변수로 우회한다.
- 첫 실행 시 Whisper·pyannote 모델을 다운로드하므로 수 분이 소요될 수 있다.
- 첫 실행 전 Hugging Face에서 `pyannote/speaker-diarization-community-1` 라이선스에 동의하지 않으면 모델 다운로드가 실패한다.
- pyannote.audio 4.0은 오디오 디코딩에 ffmpeg(shared 빌드)이 필요하다. 시스템에 없으면 화자분리 단계에서 오디오를 읽지 못한다.
- `vectorDB/metadata.json`에 `good`/`bad` 라벨 문서가 각각 없으면 해당 갈래만 조회를 건너뛰고, 그 종류의 참고 예시 없이 회의록을 생성한다(good/bad 독립 fallback — 5.1.5절 참고).

## 9. 향후 확장 (기술 로드맵)

- 화자 라벨(`SPEAKER_00` 등)과 실제 참석자 명단을 매칭하는 로직/UI 추가
- 장시간 회의를 위한 30분 단위 청킹 + 롤링 요약 처리
- 이전 회의록의 실제 내용(맥락)을 현재 회의 분석에 반영하는 기능 (5.1.5의 RAG는 구조 참고만 하며, 내용을 반영하지 않음)
- 검색 결과 재정렬을 위한 Reranker(cross-encoder) 도입
- 회의록 품질 라벨의 자동 산정(현재는 수동 라벨링 전제)
- 코퍼스(`vectorDB/`) 확장 시 청킹/컨텍스트 길이 제한 전략 고도화
- 메타데이터 필터 축 확장(회의 유형/주제 등)
