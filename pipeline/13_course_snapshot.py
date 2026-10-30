"""
13_course_snapshot.py — 훈련과정 실시간 조회가 실패할 때 보여 줄 저장본(web/api/_snapshots/courses.json)을 만든다.

범위: 시연·테스트에 쓰는 대표 직업(회계사무원, 사회복지사 등)의 NCS 세분류 코드만. 전 직업을 받으면 호출이 너무 많아 이상 트래픽이 될 수 있다(공식 FAQ Q8).
방법: 배포된 /api/courses 를 1.2초 간격으로 부른다(서버 함수가 키를 쓰므로 여기엔 키가 필요 없다). 키 형식은 courses.py 의 snapshot_key 와 같아야 한다.
실행: python pipeline/13_course_snapshot.py
"""
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://naeil-ai-jindan.vercel.app/api/courses"
JOBS = ["회계사무원", "사회복지사", "간호사", "경리사무원", "보험모집인", "영양사", "약사", "경찰관", "웹 개발자"]


def main():
    picks = json.loads((ROOT / "data/processed/ncs_picks.json").read_text("utf-8"))
    names = {j["jobNm"]: j["jobCd"] for j in json.loads((ROOT / "data/raw/job_list.json").read_text("utf-8"))}
    # 노출 과업을 이은 AI 활용 분야(21_ai_course_fields.py)가 '남아서 적응'의 첫 화면이라 함께 저장한다
    ai_fields = json.loads((ROOT / "data/processed/ai_fields.json").read_text("utf-8"))
    codes = sorted({c for n in JOBS if n in names for c in picks.get(names[n], []) + [f["code"] for f in ai_fields.get(names[n], [])]})
    items = {}
    for c in codes:
        with urlopen(f"{BASE}?ncs={c}&size=10", timeout=30) as r:
            d = json.loads(r.read().decode("utf-8"))
        if d.get("ok") and d.get("source") == "live":
            items[f"card|kw=|ncs={c}"] = {"total": d["total"], "aiTotal": d.get("aiTotal"), "courses": d["courses"]}
        time.sleep(1.2)
    out = {"savedAt": datetime.now().strftime("%Y-%m-%d"), "note": "실시간 조회 실패 시 보여 줄 저장본(대표 직업의 NCS 세분류만).", "items": items}
    (ROOT / "web/api/_snapshots/courses.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    print(f"NCS 코드 {len(codes)}개 중 {len(items)}개 저장")


if __name__ == "__main__":
    main()
