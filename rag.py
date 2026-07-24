"""
vectorDB/*.md(과거 회의록) -> 임베딩 -> ChromaDB 인덱싱

RAG의 목적은 "내용(사실) 검색"이 아니라 "구조(형식) 참고"다.
과거 회의록 중 구조가 비슷한 문서를 찾아 새 회의록을 비슷하게 잘 정리된
형식으로 작성하도록 참고 예시로 제공하는 것이지, 그 문서의 실제 내용
(고유명사·결정사항·수치 등)을 새 회의록에 반영하는 것이 아니다.

이 단계(PHASE 1)는 인덱스를 만드는 것까지가 목표이며, 품질 라벨(good/bad)
필터링과 main.py 연결은 이후 단계(PHASE 3/4)에서 다룬다.

PHASE 3에서 vectorDB/metadata.json(파일명 -> 품질 라벨 매핑)을 읽어 각 chunk의
quality 메타데이터를 실제 값(good/bad)으로 채우고, quality 필터 검색(good/bad
각각 독립적으로 대조 예시를 찾는 용도)을 추가했다. main.py 연결은 PHASE 4에서
다룬다.

PHASE 2에서 청킹/임베딩 모델/검색 방식(dense·BM25·hybrid)/top-k/Reranker/
메타데이터 필터링 6개 축을 실험한 결과, 아래 기본 동작(문서 전체 1-chunk,
text-embedding-3-small, dense 단독, top_k=2, reranker 미도입)이 이 코퍼스
규모에서 그대로 최선으로 확인되어 변경 없이 유지한다. 실험 상세는
`docs/PHASES/PHASE2_search_experiments.md` 참고.
"""

import json
import os
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions

VECTOR_DB_DIR = Path("vectorDB")
METADATA_PATH = VECTOR_DB_DIR / "metadata.json"
COLLECTION_NAME = "meeting_minutes_structure"

# OpenAI 임베딩(text-embedding-3-small) 입력 한도는 8192 토큰이다. 긴 회의는
# 전체 전사가 이 한도를 넘어 임베딩 호출이 400 에러로 실패한다. RAG는 "내용
# 검색"이 아니라 "구조 참고"가 목적이라 회의 앞부분만으로 충분하므로, 쿼리를
# 보수적인 문자 상한으로 자른다. 한국어 전사의 토큰/문자 비율은 약 1.0(측정값)
# 이라 6000자면 최악의 밀도(약 1.3)를 가정해도 8192 토큰 안에 안전하게 들어온다.
MAX_QUERY_CHARS = 6000


def _load_quality_labels() -> dict:
    """vectorDB/metadata.json(파일명 -> 품질 라벨)을 읽는다. 없으면 빈 dict."""
    if not METADATA_PATH.exists():
        return {}
    return json.loads(METADATA_PATH.read_text(encoding="utf-8"))


def _get_persist_dir() -> str:
    return os.environ.get("CHROMA_PERSIST_DIR", "chroma_db/")


def _get_embedding_function():
    # PHASE 2 실험 결과 text-embedding-3-large 대비 유의미한 품질 차이가 없어
    # small을 유지한다(docs/PHASES/PHASE2_search_experiments.md 축2 참고).
    return embedding_functions.OpenAIEmbeddingFunction(
        api_key=os.environ.get("OPENAI_API_KEY"),
        model_name="text-embedding-3-small",
        api_base="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
    )


def build_index():
    """
    vectorDB/*.md 문서를 읽어 ChromaDB 컬렉션을 (재)빌드한다.

    문서(회의 1건)를 통째로 1개 chunk로 임베딩한다. RAG의 목적이
    "구조 참고"이지 "내용 검색"이 아니므로, 문서를 잘게 쪼개면 오히려
    구조 파악이 어려워지기 때문이다.

    컬렉션이 이미 있으면 삭제 후 새로 만든다(코퍼스가 바뀌었을 때 재빌드).
    """
    client = chromadb.PersistentClient(path=_get_persist_dir())

    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass  # 컬렉션이 아직 없으면 무시하고 새로 생성

    collection = client.create_collection(
        name=COLLECTION_NAME,
        embedding_function=_get_embedding_function(),
    )

    md_paths = sorted(VECTOR_DB_DIR.glob("*.md"))
    quality_labels = _load_quality_labels()  # 파일명 -> "good"/"bad" (vectorDB/metadata.json)

    ids = [path.stem for path in md_paths]
    documents = [path.read_text(encoding="utf-8") for path in md_paths]
    metadatas = [
        {"source_path": str(path), "quality": quality_labels.get(path.name, "")}
        for path in md_paths
    ]

    if documents:
        collection.add(ids=ids, documents=documents, metadatas=metadatas)

    return collection


def find_similar_structure(query_text: str, top_k: int = 2, quality: str | None = None):
    """
    query_text와 구조가 비슷한 과거 회의록을 top_k개 검색한다.

    quality를 "good" 또는 "bad"로 지정하면 해당 라벨 문서만 대상으로
    필터링해 검색한다("good" = 지향할 구조 예시, "bad" = 지양할 구조 예시).
    quality=None이면 라벨과 무관하게 검색한다. 지정한 라벨의 문서가 코퍼스에
    하나도 없으면 ChromaDB가 빈 결과를 반환하며, 그 경우 해당 종류의 예시
    없이 진행한다(SPEC 5.1.5의 good/bad 각각 독립적인 fallback과 동일).

    PHASE 2 실험 결과 dense(임베딩 유사도) 단독 검색이 BM25/hybrid보다 나은
    신호를 보였고(한국어 조사 때문에 형태소 분석 없는 BM25는 거의 노이즈),
    cross-encoder reranker 추가도 dense와 결과가 대부분 일치해 도입하지
    않았다. top_k 기본값 2도 실험으로 재확인됨(축3/축4/축5,
    docs/PHASES/PHASE2_search_experiments.md 참고).
    """
    client = chromadb.PersistentClient(path=_get_persist_dir())
    collection = client.get_collection(
        name=COLLECTION_NAME,
        embedding_function=_get_embedding_function(),
    )
    where = {"quality": quality} if quality is not None else None
    return collection.query(query_texts=[query_text], n_results=top_k, where=where)


def get_structure_examples(query_text: str) -> dict:
    """
    새 회의 전사(query_text)를 쿼리로 good/bad 구조 참고 예시를 각각 1건씩 가져온다.

    good 예시는 지향할 구조, bad 예시는 지양할 구조로 LLM 프롬프트에 제공된다.
    각 갈래는 quality 필터로 독립 검색해 유사도 top-1 문서를 고른다. 해당 라벨
    문서가 코퍼스에 하나도 없으면 그 갈래는 None으로 둔다(SPEC 5.1.5의 good/bad
    각각 독립적인 fallback). 두 갈래 모두 None이면 예시 없이 기존과 동일하게 동작.

    반환: {"good": <문서 텍스트 또는 None>, "bad": <문서 텍스트 또는 None>}
    어떤 예시 문서가 참고되었는지는 콘솔 로그로 남긴다(PHASE 4 확인용).
    """
    query_text = query_text[:MAX_QUERY_CHARS]  # 임베딩 8192 토큰 한도 준수(위 상수 주석 참고)
    examples = {}
    for quality in ("good", "bad"):
        result = find_similar_structure(query_text, quality=quality)
        documents = result.get("documents") or [[]]
        ids = result.get("ids") or [[]]
        if documents[0]:
            examples[quality] = documents[0][0]
            print(f"[RAG] {quality} 구조 예시 참고: {ids[0][0]}")
        else:
            examples[quality] = None
            print(f"[RAG] {quality} 구조 예시 없음 -> 해당 갈래는 예시 없이 진행")
    return examples


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()  # 단독 실행 시 .env에서 OPENAI_API_KEY 로드

    print("[rag] 인덱싱 시작...")
    collection = build_index()
    print(f"[rag] 인덱싱 완료: {collection.count()}개 문서 저장됨")
