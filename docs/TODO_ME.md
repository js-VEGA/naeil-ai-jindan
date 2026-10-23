# 내가 해야 할 일

형식: [ ] 할 일 — 어디서 / 무엇을 / 결과 저장 위치 / 예상 소요 / 기한

## 1. 키 넣기 (10분, 오늘)
- [ ] 프로젝트 루트에 `.env` 파일 만들기 — VS Code에서 새 파일 `.env` / `.env.example`을 복사해 세 줄에 값 채우기 / 저장 위치: C:\Users\imjin\Desktop\naeil-ai-jindan\.env / 값은 채팅·코드에 붙이지 않는다 / 10/23
    - WORK24_JOB_KEY (고용24 직업정보 인증키), WORK24_TRAIN_KEY (훈련과정 인증키), ENNOIA_API_KEY (엔노이아 에이전트 배포 후 상단 코드 버튼 예제)
- [ ] 확인 — PowerShell: `python scripts\check_keys.py` (있는지만) → 이상 없으면 `python scripts\check_keys.py --ping` (실제 호출 각 1회) / 결과 알려 주기(성공/실패만) / 1분

## 2. 수집 (오늘 밤 시작, 약 1시간, 컴퓨터를 켜 둔다)
- [ ] `python pipeline\01_collect.py --probe` — 특히 212L50/212D50 응답 형식 확인(파라미터가 추정이라 틀릴 수 있음). 실패하면 로그(logs\collect_*.log) 마지막 줄을 알려 주기 / 호출 8회 / 2분
- [ ] `python pipeline\01_collect.py` — 전체 수집. 중간에 멈추면 같은 명령으로 이어서 받는다. 연속 실패로 자동 중단되면 1시간 쉬고 재실행 / 결과: data\raw\ / 약 45~60분
- 절대 동시에 두 개 실행하지 않는다(IP 차단 위험, FAQ Q8).

## 3. Vercel 배포 (30분, 10/23 밤 관문)
- [ ] https://vercel.com 가입/로그인(GitHub 연동 권장) 후 터미널에서 `vercel login` (지금은 로그인 안 된 상태)
- [ ] GitHub에서 비공개 저장소를 만들고 주소를 알려 주기 — 원격은 내가 연결한다
- [ ] Vercel 프로젝트 생성: Root Directory = `web`, Environment Variables에 `WORK24_JOB_KEY`, `WORK24_TRAIN_KEY`, `ENNOIA_API_KEY` 세 개 입력(Production)
- [ ] 배포 후 주소 알려 주기. 확인: `https://<주소>/api/courses?keyword=회계` 가 과정 목록(JSON)을 주는지. 실패하면 "Vercel에서 고용24 호출 불가" 신호이므로 바로 알려 주기

## 4. 결정 필요
- [ ] 이의 신청 창구: 구글 폼 같은 공개 주소를 만들어 알려 주기 → Vercel 환경변수 `VITE_APPEAL_URL`로 넣는다(없으면 버튼이 안내 문구만 띄움) / 10/27까지
- [ ] 엔노이아 에이전트의 용도(채점? 설명 생성?)를 알려 주기 — 명세에 엔노이아 항목이 없어 어디에 쓸지 정해야 한다 / 10/25까지
- [ ] 12개 API 중 212D07(업무활동)은 seed/data/activities_all.csv가 이미 있어 재수집하지 않기로 했다. 서비스가 '12종 호출'을 보여야 하면 알려 주기(그러면 492회 추가 호출)
