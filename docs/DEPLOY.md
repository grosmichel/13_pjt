# 배포 안내

배포 환경(서버 종류·도메인)은 아직 정하지 않았다. 아래는 어느 환경에서나 같은 공통 절차다.

## 구성

| 프로세스 | 주소 | 역할 |
|---|---|---|
| Django (waitress) | 127.0.0.1:8000 | API(`/api/v1/`), 관리자(`/admin/`), 빌드된 Vue 화면(그 밖의 주소) |
| 계산 엔진 (FastAPI, uvicorn) | 127.0.0.1:8001 | 근무표 계산(CP-SAT)과 AI 검토(GMS). Django만 호출한다 |

- 브라우저는 엔진을 직접 호출하지 않는다. Django는 같은 장비의 루프백 주소(127.0.0.1)에 있는 엔진만 허용한다.
- 외부 공개는 리버스 프록시(nginx 등)가 443을 받아 127.0.0.1:8000으로 넘긴다. 8001은 외부에 열지 않는다.
- 모의 응답 모드는 없다. 모든 계산은 엔진이 하고, 확정은 Django 독립 검증을 통과한 결과만 가능하다.

## 환경 변수

저장소 루트의 `.env.example`을 `.env`로 복사해 값을 채운다. 파일이 없으면 기본값(로컬 개발용)으로 동작한다. 배포에서 반드시 정할 값은 다음과 같다.

| 이름 | 배포 값 |
|---|---|
| `DJANGO_SECRET_KEY` | 50자 이상 임의 문자열. 비우면 `backend/.local-secret.key`를 자동 생성해 쓴다 |
| `DJANGO_DEBUG` | `0` |
| `ALLOWED_HOSTS` | 서비스 도메인 (예: `shift.example.com`) |
| `DJANGO_HTTPS` | HTTPS로 서비스하면 `1`. 프록시가 `X-Forwarded-Proto`를 넘겨야 한다 |
| `CSRF_TRUSTED_ORIGINS` | 서비스 주소 (예: `https://shift.example.com`) |
| `PUBLIC_APP_URL` | 서비스 주소. 초대·비밀번호 메일의 링크에 쓴다 |
| `APP_MODE` | `demo`. `production`은 법령 최신성·근무 이력 검증 연동 전까지 계산이 막힌다 |
| `WORKSPACE_DIR` | 사업장 비교 사본을 둘 비공개 디렉터리 (기본: 저장소 `data/workspaces`) |
| `DB_ENGINE` 등 | 기본 SQLite(`backend/db.sqlite3`, `SQLITE_PATH`로 변경). 여러 서버를 쓰면 MySQL |

엔진의 GMS 키는 `backend/.env`에 둔다 (`backend/.env example` 참고: `GMS_API_KEY`, `GMS_BASE_URL`). 두 `.env` 파일은 커밋하지 않는다.

## 설치와 초기화

```bash
python -m venv venv
venv/Scripts/pip install -r requirements.txt      # Linux: venv/bin/pip

cd frontend
npm ci
npm run build                                     # frontend/dist -> Django가 같은 주소로 제공
cd ../backend

python manage.py migrate
python manage.py loaddata v4_workspace           # 시연 데이터 (아래 주의 참고)
python manage.py collectstatic --noinput          # 관리자 화면 정적 파일
python manage.py check --deploy
```

- `backend/planner/fixtures/v4_workspace.json`은 v4 파생 자료라 저장소에 올리지 않는다. 서버에 따로 복사한 뒤 `loaddata`한다.
- 이 fixture에는 시연 계정(`demo_*`, `admin`)이 들어 있다. 비밀번호는 팀 안에서만 전달하고, 외부에 공개하는 서버라면 적재 직후 바꾸거나 계정을 비활성화한다.
- `check --deploy`의 HSTS 하위 도메인·preload 경고 2건은 도메인 정책이 정해진 뒤 판단한다.

## 실행

`backend` 폴더에서 두 프로세스를 띄운다 (`--reload` 없이).

```bash
python -m uvicorn engine.api.main:app --host 127.0.0.1 --port 8001
waitress-serve --listen=127.0.0.1:8000 config.wsgi:application
```

waitress는 Windows와 Linux에서 같은 명령으로 동작한다. 서비스 등록(systemd, Windows 서비스 등)은 배포 환경이 정해지면 추가한다.

리버스 프록시 예 (nginx):

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 180s;   # 계산·AI 검토는 수십 초 걸릴 수 있다
}
```

## 배포 후 확인

1. `GET /api/v1/auth/csrf/` 200, 첫 화면(`/`)과 새로고침한 하위 주소(예: `/schedules`)가 열린다.
2. 관리자 로그인 → 근무표 생성 → 확정 → 직원 계정의 내 근무표에 표시.
3. 확정표에서 결근 조율 → 대안 계산 → 직원 동의 → 재계산 확정.
4. 근무표 화면의 AI 검토 (GMS 키 필요).

## 로컬 개발

루트 `.env`에 `DJANGO_DEBUG=1`을 두고 `python manage.py runserver`, 엔진은 `--reload`로 띄운다. 화면은 `frontend`에서 `npm run dev`(5173, `/api`는 8000으로 프록시)로 연다. `frontend/dist`가 있으면 8000번에서도 빌드된 화면이 열리므로, 개발 중에는 5173을 사용한다.
