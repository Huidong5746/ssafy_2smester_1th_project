"""
transcript(발화 로그) -> LLM -> 구조화된 회의록 데이터(MeetingMinutes)

핵심: 프롬프트로 "이 형식 지켜줘"라고 부탁하는 게 아니라,
Structured Outputs로 스키마를 강제합니다.
-> 모델이 스키마를 벗어난 필드/형식을 만들어낼 수가 없음.
"""

import os

from openai import OpenAI

from schema import MeetingMinutes, TranscriptSegment

client = OpenAI(
    api_key=os.environ.get("OPENAI_API_KEY"),
    base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
)

MODEL = "gpt-5"  # 필요에 맞게 gpt-5-mini, gpt-4o 등으로 교체 가능

SYSTEM_PROMPT = """\
너는 팀 회의록을 작성하는 전문 서기다. 아래 규칙을 반드시 지켜라.

1. 실제로 결론이 난 내용만 decisions에 넣어라. 논의만 하다 끝난 건 open_issues로 분류하라.
2. action_items의 assignee는 발화에서 담당자가 명시적으로 언급된 경우에만 채우고,
   그렇지 않으면 반드시 null로 두어라. 절대 추측해서 채우지 마라.
3. 모든 decisions와 action_items에는 근거가 된 발화의 타임스탬프를 반드시 포함하라.
4. summary는 3~5문장으로, 회의의 핵심 목적과 결과 중심으로 작성하라.
5. 화자 라벨(SPEAKER_00 등)은 실명이 아니므로, 굳이 실명으로 바꾸려 하지 말고 라벨 그대로 사용하라.
6. transcript에 없는 내용을 지어내지 마라. 근거가 불분명하면 포함하지 마라.
"""


def _build_example_guidance(good_example: str | None, bad_example: str | None) -> str | None:
    """RAG로 찾은 good/bad 구조 예시를 프롬프트용 참고 블록으로 만든다.

    핵심: 예시의 실제 내용이 아니라 구조/전개 방식만 참고하라는 지시를 명확히 한다.
    good/bad 둘 다 없으면 None을 반환해 기존과 동일하게 동작하도록 한다.
    """
    if good_example is None and bad_example is None:
        return None

    parts = [
        "아래는 회의록 '구조' 참고 예시다. 반드시 정보를 조직화하는 방식"
        "(섹션 구성, 논의->결정->액션아이템으로 이어지는 전개 방식 등)만 참고하고, "
        "예시의 실제 내용(고유명사·결정사항·수치 등)은 새 회의록에 절대 반영하지 마라. "
        "예시는 이번 회의와 무관한 과거 회의록이므로 그 내용을 가져오면 안 된다.",
    ]
    if good_example is not None:
        parts.append(
            "[지향할 구조 예시 — 잘 정리된 회의록]\n"
            "이 예시의 실제 내용이 아니라 구조/전개 방식만 참고하라.\n"
            "--- 예시 시작 ---\n"
            f"{good_example}\n"
            "--- 예시 끝 ---"
        )
    if bad_example is not None:
        parts.append(
            "[지양할 구조 예시 — 구조적으로 미흡한 회의록]\n"
            "이 예시의 실제 내용이 아니라 어떤 점이 구조적으로 미흡한지만 참고해서 "
            "그 방식을 반복하지 마라.\n"
            "--- 예시 시작 ---\n"
            f"{bad_example}\n"
            "--- 예시 끝 ---"
        )
    return "\n\n".join(parts)


def _format_transcript(segments: list[TranscriptSegment]) -> str:
    lines = []
    for seg in segments:
        ts = _seconds_to_hhmmss(seg.start)
        lines.append(f"[{ts}] {seg.speaker}: {seg.text}")
    return "\n".join(lines)


def _seconds_to_hhmmss(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def extract_meeting_minutes(
    segments: list[TranscriptSegment],
    good_example: str | None = None,
    bad_example: str | None = None,
) -> MeetingMinutes:
    transcript_text = _format_transcript(segments)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    example_guidance = _build_example_guidance(good_example, bad_example)
    if example_guidance is not None:
        messages.append({"role": "system", "content": example_guidance})
    messages.append(
        {
            "role": "user",
            "content": (
                "아래는 회의 전사 원문(화자, 타임스탬프 포함)이다. "
                "이 내용을 분석해서 구조화된 회의록 데이터를 채워라.\n\n"
                f"{transcript_text}"
            ),
        }
    )

    print("[추출] OpenAI API 호출 중...")
    response = client.responses.parse(
        model=MODEL,
        input=messages,
        text_format=MeetingMinutes,
    )

    if response.output_parsed is None:
        refusal = None
        for output in response.output:
            if output.type == "message":
                for content in output.content:
                    if content.type == "refusal":
                        refusal = content.refusal
        raise RuntimeError(
            "모델이 구조화된 응답을 반환하지 않았습니다. refusal: " + str(refusal)
        )

    print("[추출] 완료")
    return response.output_parsed
