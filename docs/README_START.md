# 시작 방법 (10분)

## 1. 폴더 만들기
- 위치: 사용자 폴더의 `source` 아래를 권장 (OneDrive가 동기화하는 Documents·Desktop은 피한다. node_modules 때문에 느려진다).
- PowerShell:
  mkdir ~\source\naeil-ai-jindan
- 이 zip을 풀어서 `seed` 폴더는 그대로, `CLAUDE.md`는 프로젝트 루트에 둔다.
- `templates` 안의 두 파일은 나중에 Claude Code가 `docs\PROGRESS.md`, `docs\TODO_ME.md`로 옮긴다.

## 2. VS Code에서 폴더 열고 Claude Code 실행 → 아래 첫 프롬프트를 붙여 넣는다

```
CLAUDE.md와 seed/ 폴더를 먼저 읽어. 내 일 AI 진단의 2차 개발(10/23~11/5)을 시작한다.
오늘(1일차) 목표:
1) 폴더 구조 만들기: docs/ pipeline/ data/ eval/ web/ scripts/ logs/ (seed/는 읽기 전용 원본으로 둔다)
2) .gitignore(.env 포함), .env.example(변수명만), scripts/check_keys.py(키가 있는지만 확인하고 값은 마스킹), scripts/secret_scan.py
3) git 저장소 초기화. 원격은 만들지 말고 내가 GitHub 비공개 저장소를 만든 뒤 알려줄게.
4) web/: 파일럿 12개 직업(seed/pilot)으로 동작하는 최소 사이트. 직업 선택 → 과업 체크 → 판정 표시까지. Vite + React 정적 빌드를 기본으로 하되 더 단순한 방법이 있으면 이유와 함께 제안해.
5) Vercel 배포용 설정과 web/api/courses.py(훈련과정 310L01 조회 함수). 키는 환경변수에서만 읽는다.
6) pipeline/01_collect.py: 직업 492개의 상세(212D01·D02·D04·D05, 212L50·D50)를 호출 간격 1초 이상으로 한 번만 받아 data/raw에 저장. 중단 후 이어서 실행할 수 있게 하고 진행 로그를 logs/에 남겨.
각 단계는 실행해서 확인하고, docs/PROGRESS.md를 갱신하고, 내가 해야 할 일은 docs/TODO_ME.md에 단계별로 적어 줘.
키 값은 절대 출력하지 마. 키는 내가 .env에 넣을게.
```

## 3. 키를 .env에 넣기 (내가 직접)
프로젝트 루트의 `.env` 파일에 아래 세 줄을 쓴다. 값은 채팅·코드·README에 붙이지 않는다.
  WORK24_JOB_KEY=...        (고용24 직업정보 인증키)
  WORK24_TRAIN_KEY=...      (고용24 훈련과정 인증키)
  ENNOIA_API_KEY=...        (엔노이아: 에이전트 만들고 배포 → 상단 코드 버튼 예제에서 확인)
같은 이름 세 개를 Vercel 프로젝트의 Environment Variables에도 넣는다.

## 4. 이 대화와 폴더 연결
- 폴더가 만들어지면 Claude 데스크톱 앱에서 이 대화에 그 폴더를 연결한다(또는 대화에서 "폴더 연결해줘"라고 하면 접근 요청을 띄운다).
- 이 대화가 읽는 것: docs/PROGRESS.md, docs/TODO_ME.md, data/run_meta.json, eval/ 결과 파일.
- `.env`는 이 대화에서도 읽지 않는다.
