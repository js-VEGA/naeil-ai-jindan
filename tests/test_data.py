"""
화면에 나가는 정적 데이터 시험(네트워크·AI 호출 없음).

왜: 492개 직업·3천여 과업은 사람이 다 읽을 수 없다. AI가 만든 문구에 금지 표현이 끼거나, 판정과 어긋나거나,
    파일이 깨져도 화면을 열어 보기 전에는 모른다. 데이터를 다시 만들 때마다 약속(CLAUDE.md 화면 규칙)을 자동으로 확인한다.
실행(프로젝트 루트): python -m unittest discover -s tests
"""
import glob
import json
import re
import unittest
from pathlib import Path

JOBS = Path(__file__).resolve().parent.parent / "web" / "public" / "data" / "jobs"
# '직업이 사라진다' 류 단정과 사용자에게 뜻이 없는 내부 용어
BANNED = re.compile(r"사라[지진질]|없어[지진질]|대체[되된될]|일자리|실직|해고|\bE[012]\b|LLM")


class Data(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads((JOBS / "index.json").read_text("utf-8"))
        cls.jobs = [json.loads(Path(f).read_text("utf-8")) for f in glob.glob(str(JOBS / "K*.json"))]

    def test_counts_match(self):
        self.assertEqual(len(self.jobs), 492)
        self.assertEqual(len(self.index["jobs"]), 492)
        self.assertEqual({j["jobCd"] for j in self.jobs}, {j["jobCd"] for j in self.index["jobs"]})

    def test_labels_and_reasons(self):
        for j in self.jobs:
            for t in j["tasks"]:
                self.assertIn(t["label"], ("E0", "E1", "E2", "과업아님"), t["id"])
                if t["label"] != "과업아님":
                    self.assertTrue(t["reason"], t["id"])  # 판정마다 근거 한 문장(화면 규칙)

    def test_exposure_range(self):
        for j in self.index["jobs"]:
            if j["e"] is not None:
                self.assertTrue(0 <= j["e"] <= 1, j["jobNm"])

    def test_units_point_to_real_units(self):
        for j in self.jobs:
            codes = {u["code"] for u in j["units"]}
            for t in j["tasks"]:
                if t.get("unit"):
                    self.assertIn(t["unit"], codes, t["id"])
                    self.assertIn(t["fit"], ("high", "medium", "low"), t["id"])

    def test_adjacent_jobs_exist(self):
        all_cd = {j["jobCd"] for j in self.jobs}
        for j in self.jobs:
            for a in j["adjacent"]:
                self.assertIn(a["jobCd"], all_cd)

    def test_ai_copy_rules(self):
        # 19_task_coach.py 문구: 금지어 없음, 해요체, 사람 몫은 항상, AI 중심·보조는 AI 몫도
        for j in self.jobs:
            if j.get("summary"):
                self.assertIsNone(BANNED.search(j["summary"]), j["jobNm"])
                self.assertTrue(j["summary"].endswith("요."), j["jobNm"])
            for t in j["tasks"]:
                if t.get("why"):
                    for k in ("why", "ai", "human"):
                        self.assertIsNone(BANNED.search(t.get(k) or ""), t["id"])
                    self.assertTrue(t["why"].endswith("요."), t["id"])
                    self.assertTrue(t["human"], t["id"])
                    if t["label"] in ("E1", "E2"):
                        self.assertTrue(t["ai"], t["id"])


if __name__ == "__main__":
    unittest.main()
