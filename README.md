# Shift Planner

**AI 기반 교대 근무표 자동 생성 및 조건 조율 서비스**

SSAFY 16기 구미 캠퍼스 1반 10조 | Python 관통 프로젝트

## 1. 프로젝트 소개

교대 근무표를 작성할 때는 직원별 근무 가능 시간, 계약, 자격, 휴가, 근로시간 및 필요 인원을 동시에 고려해야 합니다. 확정 이후 휴가나 결원이 발생하면 기존 근무표를 다시 조정해야 하는 어려움도 있습니다.

Shift Planner는 OR-Tools를 활용해 근무표를 자동 생성하고, 조건 충돌이나 결원 발생 시 기존 배정의 변경을 최소화하는 대안을 제공합니다. 관리자는 대안을 비교하고 직원의 동의를 받아 근무표를 확정하며, 직원은 개인 근무 일정과 휴가를 관리할 수 있습니다.

- 개발 기간: 2026.12.03 ~ 2026.12.24 (계획 기준)
- 실행 방법: [실행 가이드](./EXECUTION_GUIDE.md)

### 팀원 및 역할

| 팀원 | 담당 업무 |
|---|---|
| 박채욱 | Vue, Django REST API, DB 설계 및 데이터 관리, 인증·권한, 커뮤니티, 법령 API·LLM 분석, 웹·엔진 통합 |
| 박종현 (팀장) | FastAPI, OR-Tools 최적화, 조건 충돌 조율, 휴가·결원 재배정, AI 근무표 검토 |

## 2. 주요 기능

| 기능 | 설명 |
|---|---|
| 사업장 관리 | 사업장별 관리자·직원 권한, 직원·계약·자격·교대·수요·가용 시간 관리, CSV 등록 및 내보내기 |
| 근무표 자동 생성 | 등록된 법령·회사 규칙과 인력 수요를 반영한 최적화, 결과 비교 및 확정 |
| 조건 조율 및 재배정 | 편성 실패·휴가·결원에 대한 대안 계산, 변경 대상 직원의 동의·거절, 재계산 및 확정 |
| 개인 근무표 및 휴가 | 월간 근무 달력, 휴가 신청·승인·반려·취소, 잔여 휴가 및 사용 이력 |
| 법령 및 AI 분석 | 현행 법령 조회, 사업장별 계산 규칙 설정, GMS 근거 분석 및 근무표 검토 |
| 근무 사례 추천 | 실제 외부 근무 사례를 목표 근로시간과 비교하여 추천 |
| 커뮤니티 | 전체·사업장 게시판 및 댓글 작성·조회·수정·삭제 |

### 주요 실행 화면

<!-- 관리자 대시보드, 근무표 생성·확정, 조건 조율·동의, 직원 달력·휴가, 법령 분석, 추천·커뮤니티 화면을 기능별로 삽입 -->

## 3. 기술 스택 및 아키텍처

| 영역 | 기술 |
|---|---|
| Frontend | Vue 3, Vite, Vue Router, Pinia, Axios, Chart.js |
| Backend | Python, Django, Django REST Framework |
| Database | SQLite (실행 검증), MySQL 연결 설정 지원 |
| Optimization | FastAPI, Pydantic, OR-Tools CP-SAT |
| Generative AI | SSAFY GMS |
| External API | 국가법령정보센터, 한국천문연구원 특일 정보, SMTP |
| Collaboration | Git, GitLab |

```mermaid
flowchart LR
    U[관리자·직원] --> V[Vue]
    V -->|REST API| D[Django REST Framework]
    D --> DB[(업무 DB)]
    D -->|계산 요청| E[FastAPI]
    E --> C[OR-Tools CP-SAT]
    D --> L[국가법령정보센터]
    D --> H[공휴일 API]
    D -->|법령 분석| G[SSAFY GMS]
    E -->|근무표 검토| G
```

Django가 인증, 권한, 업무 데이터 및 근무표 버전을 관리하고 FastAPI는 최적화 계산을 담당합니다. Django는 계산 결과를 독립적으로 검증한 뒤 저장합니다. API 키는 서버 환경변수로 관리하며 브라우저에 노출하지 않습니다.

## 4. 데이터베이스 및 ERD

![업무 모델 ERD](./design/ERD.svg)

32개 업무 모델의 논리 관계도입니다. Django 시스템 테이블은 제외했습니다.

```mermaid
erDiagram
    USER ||--o{ MEMBERSHIP : joins
    WORKPLACE ||--o{ MEMBERSHIP : has
    WORKPLACE ||--o{ EMPLOYEE : employs
    EMPLOYEE ||--o{ EMPLOYMENT_CONTRACT : has
    EMPLOYEE ||--o{ AVAILABILITY_PATTERN : declares
    WORKPLACE ||--o{ LAW_RULE : configures
    WORKPLACE ||--o{ COMPANY_POLICY : sets
    COMPANY_POLICY o|--o{ CONSTRAINT_RULE : sources
    LAW_VERSION o|--o{ CONSTRAINT_RULE : sources
    WORKPLACE ||--o{ SHIFT_TYPE : defines
    SHIFT_TYPE ||--o{ STAFFING_DEMAND : requires
    WORKPLACE ||--o{ SCHEDULE : plans
    SCHEDULE ||--o{ SCHEDULE_VERSION : retains
    SCHEDULE_VERSION ||--o{ SHIFT_ASSIGNMENT : contains
    EMPLOYEE ||--o{ SHIFT_ASSIGNMENT : receives
    EMPLOYEE ||--o{ LEAVE_REQUEST : requests
    EMPLOYEE ||--o{ LEAVE_GRANT : receives
    LEAVE_REQUEST ||--o{ LEAVE_TRANSACTION : records
    LEAVE_GRANT ||--o{ LEAVE_TRANSACTION : funds
    SCHEDULE_VERSION ||--o{ ADJUSTMENT_REQUEST : anchors
    ADJUSTMENT_REQUEST ||--o{ ADJUSTMENT_PROPOSAL : offers
    ADJUSTMENT_PROPOSAL ||--o{ ASSIGNMENT_CHANGE : proposes
    ADJUSTMENT_PROPOSAL ||--o{ EMPLOYEE_CONSENT : requires
    DATASET ||--o{ SOURCE_SCENARIO : groups
    WORKPLACE o|--o{ POST : scopes
    POST ||--o{ COMMENT : contains
```

- **사업장 분리:** Membership으로 사용자와 사업장을 연결하고 역할별 접근 권한을 관리합니다. 법령 계산 설정은 사업장별로 저장하며 `(workplace, rule_type)`의 중복을 방지합니다.
- **근무표 버전:** 배정, 계산 입력, 적용 규칙 및 지표를 보존하여 재배정 전후를 비교할 수 있습니다.
- **휴가 및 조율:** 휴가 장부, 조율안, 변경 배정 및 직원 동의를 연결합니다.
- **법령 및 데이터 출처:** 공식 법령 원문·분석 이력과 사업장별 계산 설정을 분리하고 외부 사례의 출처를 관리합니다.

세부 모델: [업무 모델](./backend/planner/models.py) · [법령 모델](./backend/lawreview/models.py)

## 5. 데이터 수집 및 전처리

[Fixture](./backend/planner/fixtures/workspace.json)는 총 **4,833건**으로, 외부·합성 사례 1,558건과 시연 운영 데이터 및 메타데이터 3,275건으로 구성됩니다. 사례 중 실제 관측·달력·집계 자료로 분류된 데이터는 1,510건이며 합성 사례는 48건입니다. 추천에 실제 활용하는 CMS PBJ 1,000건으로 핵심 데이터 500건 이상 기준을 충족합니다.

| 데이터 출처 | 건수 | 활용 |
|---|---:|---|
| [CMS PBJ 2025 Q3](https://catalog.data.gov/dataset/payroll-based-journal-employee-detail-nursing-home-staffing-2025-07-01) | 1,000 | 일별 근로시간 추천 |
| [MatchRN 2018](https://zenodo.org/records/15248072) | 100 | 근무 사례 참고 |
| [UCI Absenteeism at work](https://archive.ics.uci.edu/dataset/445/absenteeism+at+work) | 19 | 결근 사례 참고 |
| [한국남동발전 교대 달력](https://www.data.go.kr/data/15154470/fileData.do) | 365 | 교대 달력 참고 |
| [인사체크 휴가 통계](https://insacheck.com/research/leave-2026-10) | 26 | 휴가 통계 참고 |
| [ARP v5](https://data.mendeley.com/datasets/rtg2nkbnd9/4) | 48 | 합성 벤치마크 |

PBJ 추천 과정에서 이상값, 유효하지 않은 근로시간과 직무 코드를 제외하고 시간 단위를 분으로 통일합니다. 외부 사례와 실제 근무표 계산용 사업장 데이터를 구분하여 관리합니다.

데이터 이용 조건은 UCI·ARP의 CC BY 4.0, MatchRN의 CC BY-NC 4.0 표기 및 각 제공처의 이용 조건을 기준으로 확인해야 하며, 원본 전체의 재배포 허용 여부는 별도 확인이 필요합니다.

## 6. 근무 사례 추천 알고리즘

PBJ 직원-일 단위 사례에서 목표 근로시간과의 절대 차이가 작은 사례를 추천합니다. 직무 코드 필터를 선택할 수 있으며, 거리가 같으면 사례 ID로 정렬합니다. 기본 5건, 최대 20건을 반환합니다.

```text
사례 근로분 = 기록된 근로시간 × 60
추천 거리 = |사례 근로분 - 목표 근로분|
예: 7.5시간과 목표 480분의 거리 = |450 - 480| = 30분
```

추천 API: `GET /api/v1/datasets/recommendations/` · [구현 코드](./backend/planner/datasets.py)

## 7. 근무표 최적화 및 조건 조율

### CP-SAT 최적화

직원 e, 날짜 d, 교대 s의 배정 여부를 이진 변수 `x[e,d,s]`로 표현합니다. 1일 1교대, 가용 시간, 승인 휴가, 자격, 배정 잠금 및 등록된 근로시간·휴게·휴식 규칙을 반영합니다.

실근로분은 `종료분 - 시작분 - 휴게분`으로 계산하며 익일 종료 교대는 종료분에 1,440분을 더합니다.

| 기호 | 최소화 대상 |
|---|---|
| D | 최소 인원·자격·재실 부족 |
| C | 기존 배정 제거 및 신규 배정 건수 |
| T | 권장 목표 인원 부족 |
| P | 근무·휴무 선호 위반 |
| F | 직원별 총 실근로분의 최대·최소 차이 |
| O | 목표 초과 및 무수요 배정 |

- 신규 생성: `D → T → P → F → O`
- 기준표가 있는 재배정: `D → C → T → P → F → O`

각 목적을 순차적으로 최적화하며, 최소 수요를 충족하지 못한 결과는 진단 및 조율 대상으로 처리합니다.

### 조건 충돌 및 재배정

```mermaid
flowchart LR
    A[편성 실패·휴가·결원] --> B[충돌 진단 및 대안 계산]
    B --> C[관리자 선택]
    C --> D[영향 직원 응답]
    D -->|동의| E[재계산·검증]
    D -->|거절| F[대안 무효화·재검토]
    E --> G[새 버전 확정·달력 반영]
```

`GENERATE`는 신규 생성, `REPAIR`는 결원 재배정, `LEAVE_CHECK`는 휴가 영향 검토에 사용합니다. 휴가 직접 승인으로 기존 배정과 충돌하면 달력에 표시하고 후속 조율로 해소합니다. 승인 전 조율에서는 동의와 관리자 확인 후 휴가 차감 및 새 버전을 함께 확정할 수 있습니다.

사업장별 revision과 계산 스냅샷을 비교해 변경된 입력으로 이전 결과를 확정하는 것을 방지합니다.

## 8. 생성형 AI 및 외부 API

| 기능 | 구현 방식 |
|---|---|
| 법령 분석 | 국가법령정보센터의 조문을 GMS에 전달하여 지원 변수·단위·근거를 구조화된 JSON으로 추출하고 검증 |
| 사업장 규칙 평가 | 현재 사업장의 계산 규칙과 법령 근거를 비교하여 검토 의견 저장 |
| 근무표 AI 검토 | 결정적 검사 결과와 부족·변경 정보를 GMS에 전달하여 요약·권고 생성, 버전별 의견 저장 |
| 공휴일 조회 | 특일 정보 API를 통해 공휴일을 저장하고 달력에 표시 |
| 직원 초대 | SMTP 기반 초대 링크 발급 및 수락 |

GMS는 분석과 설명을 담당하고 실제 배정은 CP-SAT가 결정합니다. JSON 구조와 근거를 검증하며 AI 의견을 자동 확정 조건으로 사용하지 않습니다.

주요 코드: [법령 추출 및 검증](./backend/lawreview/extraction.py) · [근무표 AI 검토](./backend/engine/review/gms.py)

<!-- AI 주요 코드, 실제 프롬프트 및 응답 화면 캡처 삽입 -->

**적용 범위:** 계산은 관리자가 등록한 사업장별 규칙을 사용합니다. 현행 법령 분석 승인과 공식 시행일별 원문 승인은 별도이며, 공식 원문 수집 및 승인 규칙의 자동 계산 연계는 완료되지 않았습니다. 법령 준수를 자동 보장하는 서비스는 아닙니다.

<!-- 이전 모듈형 관통 프로젝트의 실제 재사용 기능·기존 경로·현재 적용 경로 및 증빙 추가 -->

## 9. 개발 과정 및 Git 협업

| 기간 (계획) | 주요 작업 |
|---|---|
| 12.03 ~ 12.10 | 주제 선정, 요구사항 분석, ERD 및 데이터 설계 |
| 12.11 ~ 12.23 | 웹·계산 엔진 개발, 데이터·외부 API 연동, 통합 및 검증 |
| 12.24 | 최종 제출 |

`paper`, `pcu` 브랜치에서 개발한 변경 사항을 Pull Request를 통해 `master`에 통합했습니다.

<!-- 실제 팀 합의 브랜치·커밋·병합 규칙과 GitLab 브랜치/커밋/MR 캡처 추가 -->

## 10. 주요 실행 검증

| 검증 항목 | 결과 |
|---|---|
| 서버 및 DB | Vue·Django·FastAPI 기동, Django 검사 오류 0건, Fixture 4,833건 적재, SQLite 무결성 검사 정상 |
| 사업장 분리 | 6개 사업장별 기본 법령 4개 적재, 신규 회사 기본값 생성, 타사 규칙·revision 보존 및 실패 삭제 롤백 확인 |
| 근무표 생성 | A사 280건 배정 및 확정, B사 INFEASIBLE 진단 |
| 계산 규칙 분리 | 동일 420분 교대에서 일 상한 419분은 INFEASIBLE, 480분은 OPTIMAL |
| 휴가·조율 | 420분 휴가 차감, 대안 선택·동의·재확정 후 달력 충돌 해소, 기존 확정 스냅샷 보존 |
| 엔진 모드 | GENERATE·REPAIR·LEAVE_CHECK 대표 입력에서 OPTIMAL |
| 추천·커뮤니티 | 실제 후보 1,000건 중 5건 추천, 게시글·댓글 CRUD 및 권한 검사 |
| 외부 API | 현행 법령 조회·사업장별 GMS 평가 성공, 이전 검증에서 법령 변수 8개 분석 및 공휴일 46건 저장 |

로컬 SQLite 환경의 대표 시나리오를 검증했습니다. 공식 시행일별 법령 수집은 제공자 권한 및 날짜 불일치로 차단됐고, 근무표 GMS 검토는 이전 검증에서 성공했으나 최신 재검증에서는 503을 반환했습니다. 실제 SMTP 발송 및 운영 MySQL·인터넷 배포는 검증하지 않았습니다.

## 11. 학습 및 회고

| 단계 | 어려웠던 점과 해결 과정 |
|---|---|
| 데이터·모델링 | 사업장별 데이터와 확정 이력을 분리하고, 실제 외부 사례와 시연 데이터를 구분했습니다. |
| 엔진 통합 | 익일 교대와 휴게시간을 분 단위로 처리하고, Django에서 계산 결과를 재검증했습니다. |
| 조율·동시성 | 계산 중 조건 변경과 직원 동의 범위의 불일치를 revision·스냅샷 검증으로 처리했습니다. |
| AI 연동 | 생성형 응답의 구조와 원문 근거를 검증하고, 분석 의견과 실제 계산 규칙을 분리했습니다. |

### 박채욱

이번 프로젝트를 통해 Django와 Vue를 활용한 웹 서비스 개발뿐만 아니라 데이터베이스 설계, 사용자 권한 관리, 외부 API 연동, AI 엔진 통합까지 서비스 개발의 전반적인 과정을 경험할 수 있었다.

특히 여러 사업장의 데이터를 독립적으로 관리하고, 근무표 계산 결과를 실제 서비스에 연결하는 과정에서 데이터 정합성과 예외 처리의 중요성을 느꼈다. 또한 법령 API와 생성형 AI를 활용하면서 외부 데이터를 단순히 사용하는 것보다 검증하고 관리하는 과정이 중요하다는 것을 배웠다.

기능 구현에 그치지 않고 실제 사용자의 관점에서 서비스를 검증하고 개선하는 경험을 통해 개발 역량을 높일 수 있었다.

### 박종현

이번 프로젝트를 통해 OR-Tools와 FastAPI를 활용하여 복잡한 근무 조건을 수학적 제약조건으로 표현하고 최적화하는 과정을 경험할 수 있었다.

근무표를 생성하는 것뿐만 아니라 휴가와 갑작스러운 결원에 대응하면서 기존 근무표의 변경을 최소화하고, 근무시간의 공정성과 인력 수요를 함께 고려하는 것이 중요하다는 것을 배웠다.

또한 생성형 AI와 최적화 알고리즘의 역할을 구분하고, 계산 결과를 웹 서비스와 연동하는 과정에서 알고리즘의 정확성뿐만 아니라 서비스 전체의 안정성과 확장성을 고려해야 한다는 점을 느꼈다.
