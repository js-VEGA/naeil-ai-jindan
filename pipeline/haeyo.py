"""
haeyo.py — 끝말 변환은 서버 함수도 쓰므로 본체는 web/api/_haeyo.py 에 둔다. 파이프라인은 여기서 가져다 쓴다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web" / "api"))
from _haeyo import all_sentences, first_sentence, to_haeyo  # noqa: E402,F401
