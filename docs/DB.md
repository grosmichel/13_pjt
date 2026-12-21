# DB 설치와 v4 검증

Django migration이 새 DB의 기준이다. 첨부한 SQL은 대조 전용이며 별도로 실행하면 같은 테이블이 충돌한다. 개발 중인 DB나 실서비스 DB에 예제 자료를 넣지 않는다. 원본을 Git과 분리하고, 프로젝트 루트의 로컬 전용 `data/`에 `07_Roster_Data_v4.zip`과 `06_ERD.sql`을 둔 경우 아래 명령을 쓴다.

## 최초 적재

가상환경을 활성화하고 `backend/`에서 실행한다. `APP_MODE=demo`에서만 허용된다. Django의 인증 테이블과 업무 테이블 26개를 구분하며 최초 가입 전에 적재한다.

```sh
python manage.py check
python manage.py migrate
python manage.py import_v4_data ../data/07_Roster_Data_v4.zip --sql ../data/06_ERD.sql --fixture fixtures/v4.json
python manage.py validate_v4_data ../data/07_Roster_Data_v4.zip --sql ../data/06_ERD.sql
python manage.py set_demo_password demo_a_manager
python manage.py set_demo_password demo_a_d1
```

두 계정은 합성 A사 관리자와 직원이다. 비밀번호는 터미널에서 두 번 입력한다. 원본 계정 89개는 적재만으로 로그인할 수 없다. `--fixture` 생략 시에도 같은 변환을 메모리에서 수행한다. `--sql`을 빼면 ZIP 내부의 동일한 기준 SQL로 검증한다. `validate_v4_data`는 읽기 전용이며 실제 업무 변경 직전 초기 검증에 쓴다. 이후 기존 DB에 다시 적재해도 같은 원본과 같은 행 내용이면 건너뛴다. 추가·수정·누락이 있으면 덮어쓰지 않고 실패한다. 비밀번호와 인증용 확장 필드는 비교에서 제외한다. 오류 수정 후 재시도할 때는 데이터가 필요한 DB를 삭제하지 말고 별도의 빈 DB를 지정한다.

## 변환과 검증 범위

- ZIP SHA-256 `2ac47c773264554539ffbc06c4e75c389760adf38a55404f21ec107105c6ad41`, SQL SHA-256 `6eebf94883c015442367cf3365e83ac20218532ff1c94656317ca49efb4f0aa6`. 다시 압축하면 해시가 달라진다. 원본 그대로 보관한다.
- SQL과 모델의 테이블·열 이름, 타입·길이·NULL·PK, FK 43개, UNIQUE 14개, CHECK 15개, 삭제 규칙과 기본값을 비교한다. 고정된 첨부 DDL만 인식한다. 업무 앱은 `planner` 하나에 두고 기능별 파일을 분리했다. Django 추가 인증 필드 및 그룹·권한 연결 테이블은 원본 업무 개수에서 제외한다. DB 서버 기본값을 추가하지 않았다. 앱에서 계정 활성 기본값과 생성·수정·수집 일시 초깃값을 제공한다. 참조된 업무 행은 PROTECT, 게시글 삭제 시 댓글은 CASCADE다.
- `db/*.json`만 FK 순서로 변환한다. 모델은 `planner.<모델명 소문자>`, id는 pk, FK는 관계명으로 매핑한다. 팀 문서의 Asia/Seoul 기준으로 시간대가 없는 일시에 +09:00을 적용하고 Django가 UTC로 저장한다. CSV, 실험용 순환표 1,400건 및 SQL seed는 중복 삽입하지 않는다. 합성 교대 그룹은 `fixtures/shift_metadata.json`으로 별도 추출한다. 원본 스냅샷 내용은 유지한다.
- PK·FK 및 사업장 일치, 계약 기간, 휴가 장부와 사용액, 동의 초기 상태, 버전 기간을 검사한다. DB 제약을 적용한 transaction.atomic 안에서 적재 후 필드별로 원본과 재대조한다. 오류 시 DB는 롤백되며 로컬에 이미 기록된 파일은 남을 수 있다. 다른 내용의 JSON 파일은 덮어쓰지 않는다.
- `loaddata fixtures/v4.json`도 빈 개발 DB에서 검증했다. 이 명령 자체에는 업무 검증과 모드 차단이 없고 별도 교대 파일도 생성하지 않으므로 기본 경로는 `import_v4_data`다.
- 자료와 파생 fixture 모두 내부 개발용이다. CMS PBJ는 10만 행 표본에서 집계한 실제 직원·일 근로시간 중 1,000건으로, 실제 시각이나 개인 교대표를 의미하지 않는다. MatchRN은 CC BY-NC 4.0, UCI와 ARP는 CC BY 4.0이며 ARP는 합성 자료다. 한국남동발전 자료는 개인 배정과 구별한다. 인사책·사규 등은 재배포 승인 전 공개하지 않는다. 원본 `validation/source_rights_review.md`와 출처 표기를 유지한다. 이 수량을 교육 평가의 핵심 데이터로 인정하는지는 별도 확인 대상이다.

## 재현 테스트

원본이 없는 경우 전체 ZIP 의존 테스트는 skip된다. PowerShell에서는 먼저 `$env:V4_ZIP=(Resolve-Path ../data/07_Roster_Data_v4.zip).Path`를 실행한 뒤 pytest를 호출한다.

```sh
V4_ZIP=../data/07_Roster_Data_v4.zip pytest -q planner/test_db.py
```

SQLite에서 빈 DB에 migration, 직접 적재 후 재실행, 검증, 별도 빈 DB의 fixture 로드를 수행했다. 두 경로 모두 4,616건이 일치했다. 테스트 5건이 통과했다. 출력 파일 충돌 시 롤백, 잘못된 ZIP과 운영 모드 차단, 비밀번호 재설정 후 재적재, 같은 건수의 내용 변경 감지, DB 제약과 삭제 정책을 포함한다.

| 업무 테이블 | 적재 전 | 적재 후 | 재실행 후 |
|---|---:|---:|---:|
| users | 0 | 89 | 89 |
| workplace | 0 | 5 | 5 |
| membership | 0 | 89 | 89 |
| dataset | 0 | 8 | 8 |
| source_scenario | 0 | 1558 | 1558 |
| employee | 0 | 84 | 84 |
| employment_contract | 0 | 84 | 84 |
| law_version | 0 | 0 | 0 |
| company_policy | 0 | 5 | 5 |
| constraint_rule | 0 | 60 | 60 |
| shift_type | 0 | 24 | 24 |
| staffing_demand | 0 | 672 | 672 |
| work_preference | 0 | 84 | 84 |
| leave_grant | 0 | 89 | 89 |
| leave_request | 0 | 10 | 10 |
| leave_transaction | 0 | 5 | 5 |
| leave_review | 0 | 5 | 5 |
| schedule | 0 | 5 | 5 |
| schedule_version | 0 | 5 | 5 |
| shift_assignment | 0 | 1680 | 1680 |
| adjustment_request | 0 | 10 | 10 |
| adjustment_proposal | 0 | 5 | 5 |
| assignment_change | 0 | 20 | 20 |
| employee_consent | 0 | 10 | 10 |
| post | 0 | 5 | 5 |
| comment | 0 | 5 | 5 |
| **합계** | **0** | **4,616** | **4,616** |

## MySQL 8.4 전환과 결과

1. 새 MySQL 8.4 InnoDB 서버에 빈 utf8mb4 DB를 만들고 별도 애플리케이션 계정에 해당 DB의 migration/업무 권한을 부여한다. 테스트 시 별도의 `test_<DB_NAME>` 생성·삭제 권한이 필요하다. 실서비스 자격증명은 테스트에 쓰지 않는다.
2. 서버에 MySQL 시간대 테이블을 준비하고 `SELECT CONVERT_TZ('2027-01-01 00:00:00','UTC','Asia/Seoul');`가 09시를 반환하는지 확인한다. 값이 NULL이면 일자 필터가 누락될 수 있다. 로컬 서버의 관리자 도구로 시간대 자료부터 설치한다.
3. Python 3.11 환경에서 `python -m pip install -r requirements.txt mysqlclient==2.3.2`를 실행한다. Linux에서 소스 빌드 시 MySQL client 개발 헤더와 라이브러리, C 컴파일러와 pkg-config가 필요하다. `.env`에 DB_ENGINE=mysql, DB_NAME, DB_HOST, DB_PORT, DB_USER, DB_PASSWORD를 지정한다. 이 단계에서는 APP_MODE=demo를 유지한다.
4. 위 최초 적재 명령과 `pytest -q`를 다시 실행한다. 초기 seed를 동일하게 재현하는 방식이다. SQLite에만 존재하는 가입·사용 기록은 복사되지 않는다. 기존 업무 DB 이관 시에는 별도 백업·매핑·검증을 거친다.

임시 MySQL 8.4.13 서버(패키지 8.4.13.1)와 mysqlclient 2.3.2를 사용했다. 이 환경에서 Unix 소켓 생성이 거부되어 127.0.0.1에만 바인드하고 임시 난수 계정으로 실행했다. 실행 세션 간 네트워크가 분리되어 서버와 검증 명령을 한 세션에서 실행했다. UTC→서울 시간 변환, migration, 빈 DB 4,616건 적재, `validate_v4_data`의 26개 테이블별 대조가 성공했다. 건수와 오류 수는 위 SQLite 결과와 같고 `pytest -q planner/test_db.py` 5건이 통과했다.

`pytest -q planner/test_concurrency.py`는 별개 DB 연결 두 개에서 같은 revision으로 휴가 승인 두 번과 근무표 확정 두 번을 각각 경쟁시킨다. 두 시나리오 모두 한 요청의 200과 나머지 요청의 409, 한 번의 상태 변경을 요구한다. 근무표 생성은 외부 응답을 대체한 테스트다. SQLite에서 이 두 테스트는 건너뛴다.
## 사업장 데이터 화면

**사업장 데이터**에서 관리자 소속의 직원·교대·수요·근무표 기간·휴가 신청 건수와 사업장 변경 번호를 확인한다. 최근 시각은 업무 DB에 기록된 마지막 휴가 신청 시각이다. ERD에 직원별 적재 출처와 업무 전역 변경 시각이 없어 v4와 직접 등록을 행 단위로 소급 판정할 수 없다.

1. 등록 양식을 내려받고 `employee_code,name,skill_codes`의 순서를 유지한다. 자격은 `|`로 구분한다.
2. UTF-8 CSV를 선택하거나 등록 영역에 놓는다. 한 번에 최대 250 KB·500행이다. 미리보기에서 행 오류와 DB 사번 중복을 확인한다.
3. 등록을 확정한다. 미리보기 시점의 변경 번호를 보내며 기존 데이터가 달라지거나 한 행이라도 실패하면 전체를 저장하지 않는다. 기존 직원의 수정과 계정 연결은 직원 관리에서 한다.
4. 직원, 계약, 근무표의 버전별 배정, 휴가, 조율 대안을 CSV로 내려받을 수 있다. 권한과 사업장 범위는 서버에서 검사한다. 근무표 CSV의 `demo_only`와 버전·계산 상태를 함께 확인한다. Excel에서도 UTF-8 CSV를 열 수 있다.

전체 v4는 이 문서의 최초 적재 명령을 사용한다. 승인 장부·근무표 버전·FK 연결을 복구하려면 전체 DB 백업이 필요하다. 실제 복원 대상과 분리된 DB에서 먼저 복원과 건수·참조 검사를 진행한다.
