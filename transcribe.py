"""
음성 파일 -> 텍스트 + 화자분리 + 타임스탬프

- STT: faster-whisper (Whisper large-v3-turbo, 로컬 실행, API 키 불필요)
- 화자분리: pyannote.audio (HuggingFace 토큰 필요, 무료)

가장 빠르게 테스트하기 위해 'small' 모델을 기본값으로 둡니다.
정확도를 높이고 싶으면 STT_MODEL_SIZE를 'large-v3-turbo'로 바꾸세요.
(모델이 클수록 정확하지만 처음 실행 시 다운로드 시간이 늘어납니다)
"""

import os
import tempfile
from dataclasses import dataclass

import soundfile as sf
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from pyannote.audio import Pipeline as DiarizationPipeline

from schema import TranscriptSegment

STT_MODEL_SIZE = os.environ.get("STT_MODEL_SIZE", "small")  # 빠른 테스트용 기본값
DEVICE = os.environ.get("DEVICE", "cpu")  # GPU 서버라면 "cuda"로 변경
COMPUTE_TYPE = os.environ.get("COMPUTE_TYPE", "int8")  # GPU면 "float16" 권장

# pyannote 화자분리 모델 사용을 위해 필요 (https://huggingface.co/pyannote/speaker-diarization-3.1)
HF_TOKEN = os.environ.get("HF_TOKEN")


@dataclass
class RawSTTSegment:
    start: float
    end: float
    text: str


def run_stt(audio_path: str) -> list[RawSTTSegment]:
    """faster-whisper로 음성 -> 텍스트 (화자 구분 없음, 시간 구간만 있음)"""
    print(f"[STT] 모델 로딩 중... (size={STT_MODEL_SIZE}, device={DEVICE})")
    model = WhisperModel(STT_MODEL_SIZE, device=DEVICE, compute_type=COMPUTE_TYPE)

    print(f"[STT] 전사 시작: {audio_path}")
    segments, info = model.transcribe(audio_path, language="ko", vad_filter=True)

    result = []
    for seg in segments:
        result.append(RawSTTSegment(start=seg.start, end=seg.end, text=seg.text.strip()))
        print(f"  [{seg.start:6.1f}s -> {seg.end:6.1f}s] {seg.text.strip()}")

    print(f"[STT] 완료. 총 {len(result)}개 세그먼트, 감지 언어: {info.language}")
    return result


def _ensure_wav(audio_path: str) -> str:
    """pyannote의 soundfile 백엔드는 m4a 등 압축 포맷을 못 읽으므로 wav로 변환"""
    if audio_path.lower().endswith(".wav"):
        return audio_path
    audio = decode_audio(audio_path, sampling_rate=16000)
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    sf.write(tmp.name, audio, 16000)
    return tmp.name


def run_diarization(audio_path: str):
    """pyannote로 화자분리. (speaker, start, end) 리스트 반환"""
    if not HF_TOKEN:
        raise RuntimeError(
            "HF_TOKEN 환경변수가 없습니다. "
            "https://huggingface.co/pyannote/speaker-diarization-3.1 에서 "
            "라이선스 동의 후 토큰을 발급받아 설정하세요."
        )

    print("[화자분리] 모델 로딩 중...")
    pipeline = DiarizationPipeline.from_pretrained(
        "pyannote/speaker-diarization-3.1", use_auth_token=HF_TOKEN
    )
    if DEVICE == "cuda":
        import torch

        pipeline.to(torch.device("cuda"))

    print("[화자분리] 분석 시작...")
    diarization = pipeline(_ensure_wav(audio_path))

    turns = []
    for turn, _, speaker in diarization.itertracks(yield_label=True):
        turns.append((speaker, turn.start, turn.end))
    print(f"[화자분리] 완료. 총 {len(turns)}개 발화 구간, 화자 수: {len(set(t[0] for t in turns))}")
    return turns


def _find_speaker(speaker_turns, start: float, end: float) -> str:
    """STT 세그먼트 시간 구간과 가장 많이 겹치는 화자를 찾음"""
    mid = (start + end) / 2
    best_speaker = "UNKNOWN"
    for speaker, s_start, s_end in speaker_turns:
        if s_start <= mid <= s_end:
            return speaker
    return best_speaker


def transcribe_with_speakers(audio_path: str) -> list[TranscriptSegment]:
    """STT + 화자분리 결과를 합쳐서 최종 transcript 반환"""
    stt_segments = run_stt(audio_path)
    speaker_turns = run_diarization(audio_path)

    merged = []
    for seg in stt_segments:
        speaker = _find_speaker(speaker_turns, seg.start, seg.end)
        merged.append(
            TranscriptSegment(speaker=speaker, start=seg.start, end=seg.end, text=seg.text)
        )
    return merged
