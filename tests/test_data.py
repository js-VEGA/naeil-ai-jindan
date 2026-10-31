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

    def test_ai_fields(self):
        # 노출 과업 → NCS 연결: 노출 과업이 없는 직업에는 없어야 하고, 이어진 과업은 실제 그 직업의 노출 과업이어야 한다
        n = 0
        for j in self.jobs:
            exposed = {t["short"] for t in j["tasks"] if t["label"] in ("E1", "E2")}
            for f in j.get("aiFields", []):
                n += 1
                self.assertEqual(len(f["code"]), 8)
                self.assertTrue(set(f["tasks"]) <= exposed, j["jobNm"])
        self.assertGreater(n, 300)

    def test_decline_is_percent(self):
        vals = [j["facts"]["decline"] for j in self.jobs if j["facts"].get("decline") is not None]
        self.assertEqual(len(vals), 492)
        self.assertTrue(all(0 <= v <= 100 for v in vals))

    def test_profile_traits(self):
        # 직업 정보의 능력·지식·환경: 이 직업 안 점수(5점) 순이고, 다른 직업과의 위치(상위 %)가 함께 있어야 한다
        for j in self.jobs:
            for g in ("abil", "knwl", "env"):
                rows = j["profile"].get(g, [])
                self.assertLessEqual(len(rows), 3)
                self.assertEqual([r["s"] for r in rows], sorted((r["s"] for r in rows), reverse=True), j["jobNm"])
                for r in rows:
                    self.assertTrue(0 < r["s"] <= 5, j["jobNm"])
                    self.assertTrue(1 <= r["top"] <= 100, j["jobNm"])
                    self.assertTrue(r["desc"], j["jobNm"])

    def test_speech_level(self):
        # 화면 문구는 해요체다. 고용24 문장도 끝말을 바꿔 내보낸다. 과업 원문(text)은 판정 대상이라 제외한다
        plain = re.compile(r"(다|니다)\.?$")
        for j in self.jobs:
            for k in ("outlook", "way"):
                v = j["facts"].get(k)
                if v:
                    self.assertTrue(v.endswith("요."), f"{j['jobNm']}: {v[-30:]}")
            for g in ("abil", "knwl", "env"):
                for r in j["profile"].get(g, []):
                    self.assertIsNone(plain.search(r["desc"]), r["desc"])
            for t in j["tasks"]:
                self.assertIsNone(plain.search(t["reason"]), t["id"])

    def test_outlook_is_a_whole_sentence(self):
        # 긴 문단을 글자 수로 자르면 문장 중간에서 끊긴다
        vals = [j["facts"]["outlook"] for j in self.jobs if j["facts"].get("outlook")]
        self.assertEqual(len(vals), 454)
        for v in vals:
            self.assertRegex(v, r"(전망|고용|일자리|수|종사자).*요\.$")
            self.assertNotIn("<", v)

    def test_wage_and_satisfaction_rank(self):
        with_sal = [j for j in self.jobs if j["facts"].get("sal")]
        self.assertGreater(len(with_sal), 400)
        for j in with_sal:
            self.assertTrue(1 <= j["facts"]["sal"]["top"] <= 100, j["jobNm"])
        # 만족도는 소수라 정수만 읽으면 68개만 남는다
        vals = [j for j in self.jobs if j["facts"].get("satis") is not None]
        self.assertEqual(len(vals), 492)
        self.assertTrue(all(1 <= j["facts"]["satisTop"] <= 100 for j in vals))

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
