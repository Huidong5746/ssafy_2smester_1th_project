"""
transcript(발화 로그) -> LLM -> 구조화된 회의록 데이터(MeetingMinutes)

핵심: 프롬프트로 "이 형식 지켜줘"라고 부탁하는 게 아니라,
tool_use(Structured Output)로 스키마를 강제합니다.
-> 모델이 스키마를 벗어난 필드/형식을 만들어낼 수가 없음.
"""

import os
import json

import anthropic

from schema import MeetingMinutes, TranscriptSegment

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

MODEL = "claude-sonnet-5"  # 필요에 맞게 claude-opus-4-8, claude-haiku-4-5-20251001 등으로 교체 가능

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


def extract_meeting_minutes(segments: list[TranscriptSegment]) -> MeetingMinutes:
    transcript_text = _format_transcript(segments)

    tool_schema = MeetingMinutes.model_json_schema()
    # Claude tool_use는 최상위에 title/description이 있어도 되지만 불필요한 $defs 참조는 그대로 둬도 동작함
    tool_schema.pop("title", None)

    print("[추출] Claude API 호출 중...")
    response = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM_PROMPT,
        tools=[
            {
                "name": "record_meeting_minutes",
                "description": "분석한 회의록 데이터를 구조화된 형태로 기록한다.",
                "input_schema": tool_schema,
            }
        ],
        tool_choice={"type": "tool", "name": "record_meeting_minutes"},
        messages=[
            {
                "role": "user",
                "content": (
                    "아래는 회의 전사 원문(화자, 타임스탬프 포함)이다. "
                    "이 내용을 분석해서 record_meeting_minutes 도구를 호출해라.\n\n"
                    f"{transcript_text}"
                ),
            }
        ],
    )

    for block in response.content:
        if block.type == "tool_use" and block.name == "record_meeting_minutes":
            print("[추출] 완료")
            return MeetingMinutes.model_validate(block.input)

    raise RuntimeError("모델이 tool_use 응답을 반환하지 않았습니다. 응답 원문: " + str(response.content))
