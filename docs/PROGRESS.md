# 진행 기록 (매 작업 세션 끝에 갱신)

## 현재 상태 (한 줄)
- 10/23 (1일차) — 뼈대·파일럿 사이트·훈련과정 함수·수집 스크립트 완성. API 키가 없어 실제 호출은 아직 한 번도 안 했다(전부 가짜 응답으로 시험).

## 점검일 관문
- [ ] 10/23 밤: 호스팅(Vercel)에서 고용24 API 호출 가능 여부 → 배포 후 /api/courses?keyword=회계 로 확인 (TODO_ME 3번)
- [ ] 10/27 밤: 전 직업 데이터로 동작하는 공개 배포
- [ ] 10/29 밤: 기능 ⑥ 완료 여부 (아니면 고정 사례로 대체)
- [ ] 11/3 밤: 두 시나리오 + 사용자 테스트 통과

## 로그 (최신이 위)
### 2026-10-23 (1일차, 저녁 추가)
- 한 일: 훈련 키가 3종(카드 310L01 / 사업주 311L01 / 일학습병행)으로 나뉜 것을 코드·CLAUDE.md·.env.example에 반영. courses.py에 kind=card|employer 추가. 첫 커밋(76개 파일, 비밀 검사 통과)을 js-VEGA/naeil-ai-jindan main에 push.
- 확인한 수치: check_keys --ping 실제 호출 3건 성공 — 212L01 <jobList> 492개, 310L01·311L01 응답 정상(scn_cnt 있음). 311L01은 310L01과 같은 파라미터로 호출했고 성공(추정이 맞았음).
- 엔노이아 사용 가능 모델(사용자 보고): Claude Sonnet 5-5·5·4-6·4-5, Opus 5-5·5·4-6, Haiku 5-5·4-5, Fable 5-1.
- 막힌 것: 없음. Vercel은 저장소가 비어 있어 폴더가 안 보였던 것(push로 해결).
### 2026-10-23 (1일차)
- 한 일:
  - 폴더 정리: seed/ (읽기 전용 원본), CLAUDE.md, docs/ pipeline/ data/ eval/ web/ scripts/ logs/
  - .gitignore(.env 먼저), .env.example, scripts/check_keys.py, scripts/secret_scan.py, git init(main) + pre-commit 훅(비밀 검사)
  - web/: Vite + React. 시작(생성형 AI 안내) → 직업 선택 → 과업 체크 → 판정 결과(판정별 한 문장 근거, 'AI 작성' 표시, 판단이 갈리는 과업, 이의 신청 버튼, 경로 3종·기본 '남아서 적응', 출처 표시). 빌드 성공(JS 151kB).
  - pipeline/00_build_pilot_web.py: 파일럿 12직업·82과업 → web/public/data/pilot.json. seed의 6회 재채점(rescore) 중 v0.2·직업명 표시 run1~3의 최빈값 사용, 3회가 다르면 '판단이 갈리는 과업'.
  - web/api/courses.py + web/vercel.json: 310L01 조회(키는 환경변수만), 6시간 캐시, 실패 시 저장본, 입력 검사.
  - pipeline/work24.py(공통: 키 마스킹·1.1초 간격), pipeline/01_collect.py(이어받기·원자적 저장·연속 실패 시 자동 중단·logs/ 기록).
- 확인한 수치 (실행해서 나온 값):
  - pilot.json: 직업 12, 과업 82, 판단이 갈리는 과업 5. 사회복지사 노출 비율 3/9 = 0.33 (CLAUDE.md의 '0.33 안팎'과 일치), 회계사무원·텔레마케터·비서 1.00, 간호사 0.00.
  - 수집 계획량: 직업 상세 4종 × 492 = 1,968회 + 목록 1회 + 사전 목록·상세 → 호출 간격 1.1초로 약 36분 이상(사전 부분 제외).
  - courses.py: 가짜 응답으로 입력 검사 6건·실시간·캐시·저장본 대체·키 비노출 통과. secret_scan: 가짜 키로 3건 정확히 검출.
- 막힌 것 / 주의:
  - API 키 없음 → 실제 호출 검증 0건. 310L01·212D0x 파라미터는 seed 키트에서 쓰던 값이고, 212L50·212D50 파라미터(target, startPage, display, dJobCd, dJobCdSeq)는 공식 문서를 못 찾아 '추정'이다. `--probe`로 먼저 확인해야 한다.
  - Vercel 로그인 안 됨.
  - 훈련과정은 임시 키워드(직업별 1개) 검색이다. 과업→NCS 연결은 아직 안 만들었다.
  - 직업 목록이 12개뿐(파일럿). 경로 중 '인접 직업 이동'·'새 분야 전환'은 자리만 있음.
  - 채점 모델이 Claude 계열이라 파일럿 모델과 같다(채점 모델 변경 없음).
- 다음:
  1. 키 입력 → check_keys --ping → 01_collect --probe → 전체 수집
  2. Vercel 로그인·환경변수·첫 배포 → /api/courses 호출 가능 여부 확인(10/23 밤 관문)
  3. 수집 후: 과업 추출(212D02 execJob) → '과업 아님' 전처리 → 492개 배치 채점(3회) + data/run_meta.json
