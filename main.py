"""
전체 파이프라인 실행

음성 파일 -> STT+화자분리 -> LLM 구조화 추출 -> MD 회의록 렌더링

실행 방법:
    python main.py path/to/audio.wav

결과물:
    output/transcript.json   (STT+화자분리 원본 결과)
    output/minutes.json      (LLM이 추출한 구조화 회의록)
    output/minutes.md        (최종 회의록 문서)
"""

import os
import sys
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # .env 파일에서 HF_TOKEN, OPENAI_API_KEY 로드

# Windows에서 torch/numpy가 각자 번들한 OpenMP 런타임이 충돌해 죽는 것을 방지
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

from transcribe import transcribe_with_speakers
from rag import get_structure_examples
from extract import extract_meeting_minutes
from render import render_markdown

OUTPUT_DIR = Path("output")


def main(audio_path: str):
    OUTPUT_DIR.mkdir(exist_ok=True)

    # 1. STT + 화자분리
    print("=" * 50)
    print("1단계: STT + 화자분리")
    print("=" * 50)
    transcript = transcribe_with_speakers(audio_path)

    transcript_json = [seg.model_dump() for seg in transcript]
    (OUTPUT_DIR / "transcript.json").write_text(
        json.dumps(transcript_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"-> output/transcript.json 저장 완료 ({len(transcript)}개 세그먼트)\n")

    if not transcript:
        print("경고: 전사 결과가 비어있습니다. 오디오 파일/언어 설정을 확인하세요.")
        return

    # 1.5. RAG 구조 참고 예시 검색 (STT -> RAG -> LLM 추출 순서)
    print("=" * 50)
    print("1.5단계: RAG 구조 참고 예시 검색")
    print("=" * 50)
    query_text = "\n".join(seg.text for seg in transcript)
    examples = get_structure_examples(query_text)
    print()

    # 2. LLM 구조화 추출
    print("=" * 50)
    print("2단계: LLM 구조화 추출")
    print("=" * 50)
    minutes = extract_meeting_minutes(
        transcript,
        good_example=examples["good"],
        bad_example=examples["bad"],
    )

    (OUTPUT_DIR / "minutes.json").write_text(
        minutes.model_dump_json(indent=2, exclude_none=False), encoding="utf-8"
    )
    print("-> output/minutes.json 저장 완료\n")

    # 3. MD 렌더링
    print("=" * 50)
    print("3단계: 회의록 렌더링")
    print("=" * 50)
    md = render_markdown(minutes, transcript)
    (OUTPUT_DIR / "minutes.md").write_text(md, encoding="utf-8")
    print("-> output/minutes.md 저장 완료\n")

    print("전체 파이프라인 완료! output/minutes.md 를 확인하세요.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("사용법: python main.py <오디오파일경로>")
        sys.exit(1)
    main(sys.argv[1])
