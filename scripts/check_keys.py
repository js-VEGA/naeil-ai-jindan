"""
키 확인: .env(또는 환경변수)에 세 키가 '있는지'만 확인한다. 값은 출력하지 않는다(길이만 보여 준다).

실행 (PowerShell, 프로젝트 루트에서):
  python scripts\\check_keys.py          # 있는지만 확인 (호출 없음)
  python scripts\\check_keys.py --ping   # 고용24 키 3개로 실제 호출 1번씩 → 키가 유효한지 확인

--ping 은 직업정보 목록(212L01) 1회, 훈련과정 310L01·311L01(각 1건) 1회씩만 부른다. 반복 실행하지 않는다(FAQ Q8).
엔노이아 키는 호출 방법이 정해지면 추가한다(지금은 존재만 확인).
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import work24  # noqa: E402  (위에서 경로를 넣은 뒤 불러야 한다)


def main():
    env_file = work24.ROOT / ".env"
    print(f".env 파일: {'있음' if env_file.exists() else '없음'}")
    ok = True
    for name in work24.KEY_NAMES:
        v = work24.get_key(name)
        if v:
            # 값 대신 길이만. 앞뒤 몇 글자를 보여 주는 것도 누출이 될 수 있어 쓰지 않는다.
            print(f"  {name:<18} 설정됨 (길이 {len(v)})")
        else:
            print(f"  {name:<18} 없음")
            ok = False

    if "--ping" in sys.argv:
        print("\n실제 호출 확인 (각 1회):")
        th = work24.Throttle()
        train_params = {"returnType": "XML", "outType": "1", "pageNum": 1, "pageSize": 1,
                        "srchTraStDt": date.today().strftime("%Y%m%d"),
                        "srchTraEndDt": (date.today() + timedelta(days=90)).strftime("%Y%m%d"),
                        "sort": "ASC", "sortCol": "2"}
        tests = [

            (work24.KEY_JOB, work24.BASE_WK, "callOpenApiSvcInfo212L01.do",
             {"returnType": "XML", "target": "JOBCD"}, "jobList"),
            (work24.KEY_CARD, work24.BASE_HR, "callOpenApiSvcInfo310L01.do", train_params, "scn_cnt"),
            # 311L01 은 310L01 과 같은 파라미터라고 '추정'했다. 실패하면 공식 명세를 확인
            (work24.KEY_EMPLOYER, work24.BASE_HR, "callOpenApiSvcInfo311L01.do", train_params, "scn_cnt"),
        ]
        for keyname, base, ep, params, probe_tag in tests:
            key = work24.get_key(keyname)
            if not key:
                print(f"  {ep}: 건너뜀 ({keyname} 없음)")
                continue
            try:
                body = work24.fetch(base, ep, {"authKey": key, **params}, th)
                root = work24.check_xml(body)
                n = sum(1 for _ in root.iter(probe_tag))
                print(f"  {ep}: 성공 (응답 안 <{probe_tag}> {n}개)")
            except Exception as e:  # 메시지는 work24 에서 이미 키를 가린 상태
                print(f"  {ep}: 실패 - {work24.redact(str(e))}")
                ok = False

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
