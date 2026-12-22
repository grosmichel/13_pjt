# 배포 준비

## 소스 제출본

프로젝트 루트에서 `python tests/package_submission.py ../shift-planner-submission.zip`을 실행한다. 스크립트는 소스와 문서, 예제 환경변수 파일, 확인한 합성 화면을 파일 패턴으로 선택한다. 기존 ZIP은 덮어쓰지 않는다. 실제 환경설정, 데이터 디렉터리와 DB, 가상환경, 설치 모듈 및 캐시는 대상에서 제외된다. 별도 제공된 원본 자료로 시연 데이터가 필요하면 README의 적재 절차를 사용한다.

운영 구성은 HTTPS 리버스 프록시가 같은 호스트의 Vue 빌드와 Django `/api/`를 서비스하는 형태다. Django를 운영용 WSGI 또는 ASGI 서버에서 실행하고 엔진과 MySQL은 사설 네트워크에 둔다. `/api/` 요청을 Vue의 SPA 폴백보다 먼저 라우팅한다. 개인 근무표와 세션 응답은 프록시 공유 캐시에서 제외한다. [Django 배포 점검표](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)

1. 운영 환경에서 `APP_MODE=production`, 정확한 `ALLOWED_HOSTS`, HTTPS `PUBLIC_APP_URL`, 고유한 Django 서명 키와 MySQL 연결을 주입한다. 법령, GMS, AI 서버와 SMTP의 인증값은 각각 서버 환경에 주입한다.
2. 프록시가 HTTPS를 종료하는 경우에만 `DJANGO_TRUST_HTTPS_PROXY=1`을 사용한다. 인입 `X-Forwarded-Proto`를 프록시에서 제거하고 검증된 연결 스킴으로 다시 설정한다. Django 포트는 프록시에서만 접근하도록 제한한다. [Django 프록시 HTTPS 설정](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header)
3. DB 백업을 생성하고 스테이징 DB에 복원한 뒤 `python manage.py migrate --plan`, `python manage.py migrate`, `python manage.py check --deploy --fail-level WARNING`을 확인한다. `npm run build` 결과의 `frontend/dist`를 서비스한다.
4. HTTPS에서 로그인과 CSRF, 사업장별 권한, 직원 달력 갱신, 초대 메일 수신, 주기 법령 작업, AI 장애 시 기존 배정 보존을 확인한다. 운영 확정은 팀 엔진 계약과 법령 검증에 필요한 증거가 확인된 뒤 점검한다.

롤백은 이전 Vue 및 Django 릴리스로 전환하고 DB 마이그레이션 호환성을 확인한다. 데이터 복구는 검증한 백업 절차를 따른다. 현재 작업의 실제 배포·복원·HTTPS 실기기 검증은 대기 상태다.

로컬 운영 설정 검사에서 HSTS 하위 도메인 적용과 브라우저 preload에 관한 `security.W005`, `security.W021` 두 경고가 나타났다. 배포 도메인 전체가 HTTPS를 지원하는지 확인한 뒤 해당 정책을 결정한다. [Django HSTS 설명](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-hsts-include-subdomains)
