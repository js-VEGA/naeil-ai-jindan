"""
08_export_prompt.py — 서버 함수(web/api/score.py)가 쓰는 채점 프롬프트를 pipeline/scoring.py 에서 내보낸다.
배치 채점과 실시간 채점이 '같은 프롬프트'를 쓰도록(CLAUDE.md: 같은 모델·같은 기준) 파일로 복사해 둔다.
사용: scoring.py 의 PROMPT 를 바꿨다면 반드시 다시 실행하고 커밋한다.
"""
from pathlib import Path

import scoring

out = Path(__file__).resolve().parent.parent / "web" / "api"
(out / "_score_prompt.txt").write_text(scoring.PROMPT, "utf-8")
(out / "_score_prompt.sha").write_text(scoring.PROMPT_SHA, "utf-8")
print("내보냄: web/api/_score_prompt.txt, 해시", scoring.PROMPT_SHA)
