"""
커밋 전 비밀 검사 (CLAUDE.md 절대 규칙 2)

검사 내용
  1) .env 가 git 에 추적(또는 스테이징)되어 있는가
  2) 커밋될 파일 안에 실제 키 값(.env 에 있는 값)이 들어 있는가  ← 가장 확실한 검사
  3) 키처럼 보이는 패턴(authKey=긴문자열, 'KEY = "..."' 대입, sk- 로 시작하는 토큰 등)

실행 (프로젝트 루트):
  python scripts\\secret_scan.py            # 스테이징된 파일 + 추적 중인 파일 전체
  python scripts\\secret_scan.py --staged   # 스테이징된 파일만 (pre-commit 훅이 이 방식으로 부른다)

찾으면 '파일:줄 번호 + 무엇이 걸렸는지'만 출력하고, 찾은 문자열 자체는 출력하지 않는다. 종료 코드 1.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import work24  # noqa: E402

# 패턴: (이름, 정규식). 값 부분이 8자 이상일 때만 잡아서 빈 견본(.env.example)은 통과시킨다.
PATTERNS = [
    ("authKey 값", re.compile(r"authKey=[A-Za-z0-9\-_%]{8,}")),
    ("키 변수 대입", re.compile(r"(WORK24_[A-Z_]*KEY|ENNOIA_API_KEY)\s*[=:]\s*['\"]?[A-Za-z0-9\-_]{8,}")),
    ("sk- 토큰", re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}")),
    ("Bearer 토큰", re.compile(r"Bearer\s+[A-Za-z0-9\-_.]{20,}")),
    ("개인키 블록", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".ico", ".woff", ".woff2", ".zip"}
SKIP_FILES = {"scripts/secret_scan.py"}  # 패턴 정의 자체가 걸리지 않도록


def git(*args) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        sys.exit(f"git 실행 실패: {out.stderr.strip()}")
    return [l for l in out.stdout.splitlines() if l.strip()]


def main():
    staged_only = "--staged" in sys.argv
    staged = git("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    files = staged if staged_only else sorted(set(staged) | set(git("ls-files")))

    problems = []
    # 1) .env 추적 여부
    tracked_env = [f for f in set(files) | set(git("ls-files"))
                   if Path(f).name == ".env" or (Path(f).name.startswith(".env.") and Path(f).name != ".env.example")]
    for f in tracked_env:
        problems.append(f"{f}: .env 파일이 git 에 올라가 있음 → git rm --cached {f}")

    # 2) 실제 키 값 (메모리에서만 비교, 출력 안 함)
    work24.load_env()
    secrets = [(n, v) for n in work24.KEY_NAMES if (v := work24.get_key(n)) and len(v) >= 8]

    for f in files:
        p = ROOT / f
        if f in SKIP_FILES or p.suffix.lower() in SKIP_SUFFIX or not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for n, v in secrets:
                if v in line:
                    problems.append(f"{f}:{i}: 실제 키 값({n})이 들어 있음")
            for name, rx in PATTERNS:
                if rx.search(line):
                    problems.append(f"{f}:{i}: 키로 보이는 패턴({name})")

    scope = "스테이징된 파일" if staged_only else "스테이징 + 추적 파일"
    if problems:
        print(f"[비밀 검사 실패] {scope} {len(files)}개 중 문제 {len(problems)}건:")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print(f"[비밀 검사 통과] {scope} {len(files)}개, 실제 키 값 대조 {len(secrets)}종")


if __name__ == "__main__":
    main()
