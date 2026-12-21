# 팀장 원본 실행 (Windows Git Bash)

`fp.zip` 전체를 `team_ai/fp/`에 원본 그대로 보존했다. 이 ZIP의 실제 엔진 경로는 `engine/api/main.py`이며 내부 import도 `engine.*`이다. 팀장이 알려준 `backend.engine.api.main`은 이번 첨부본에는 존재하지 않는다. 팀장 최신 브랜치에서 경로가 달라졌다면 그 브랜치의 명령을 따른다.

13-pjt 최상위에서 새 터미널:

```bash
cd team_ai/fp
py -3.11 -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
python -m uvicorn engine.api.main:app --port 8001 --reload
```

Swagger: http://127.0.0.1:8001/docs

서버 중지 후 엔진 테스트: `python -m pytest engine/tests -q`.
원본 requirements에는 uvicorn, fastapi, ortools가 이미 포함되어 있다. 법령 기능은 별도의 `.env`와 실제 키가 필요하다. 키는 배포하거나 커밋하지 않는다.

웹은 기존 README의 방식으로 독립 실행한다. Django의 AI_MOCK=1을 유지한다. 실제 엔진은 GENERATE만 구현하고 인증 및 요청/응답 계약이 웹과 다르므로 AI_MOCK=0으로 전환하지 않는다. 웹 호출부는 기존 backend/planner/solver_payload.py에 유지했다. 계약 합의 후 실제 연결을 검증한다.

원본 교체 시 fp 폴더 전체를 새 버전으로 교체하고 의존성을 다시 설치한다. 원본의 .git도 보존했으므로 외부 프로젝트에 중첩 저장소를 무심코 git add 하지 않는다. 상위 저장소에서는 team_ai/fp/를 제외한다.
