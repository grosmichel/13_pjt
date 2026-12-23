# 교대근무표 데이터 설명 및 출처 — v4

SSAFY 16기 구미 1반 10조 | 2026-12-15 | 교육용 내부 개발 자료

## 1. 데이터 개요

실제 공개자료, 외부 합성 벤치마크, 법령·규정 참고자료, 자체 합성 사업장 데이터를 구분한다. 서로 다른 출처의 직원이나 사업장을 동일인·동일 조직으로 연결하지 않는다. 본 문서는 v4 ZIP 내부 manifest, README, 검증 보고서와 실제 DB JSON 파일 수량을 바탕으로 작성했다. 출처 이용조건은 기존 검토 기록을 옮긴 것으로 이번 문서 작성에서 웹 재검증한 것은 아니다.

| 자료 | 성격 | 전처리 및 활용 |
|---|---|---|
| CMS PBJ 2025 Q3 | 실제 근무시간 | 첫 100,000행 → 시설·직원·일 99,630건, 22시설, 2,795 시설-직원 기준; 43개 직무 조합 기술통계; DB 1,000건 후보 |
| MatchRN 2018 | 실제 설문 | 1,962행 → 유효 시작·종료 구간 8,270건, 불완전 23건 분리; 조사연도 2018/제공 타임스탬프 2023 유지 |
| UCI Absenteeism at work | 실제 결근 관측 | 740행, 양의 결근시간 696건, 전체 평균 6.9243시간; 시간 분포만 저장 |
| 한국남동발전 근태정보 | 실제 공개 교대 달력 | 365행, 코드 보존 및 명목 시간대 추가, 미확인 코드 5건 |
| 인사책 휴가 통계 | 실제 공개 집계 | 26행(공개 21, 비공개 4, 병합 1) 유지 |
| ARP v5 | 외부 합성 | 48개 인스턴스, 1,597개 해시 검증, 9개 핵심 테이블 평탄화 |
| 근로기준법·시행령 | 공식 법령 스냅샷 | 조문 128+74=202개; 시행일 검토 후보 |
| 실제 규정 | 참고 문서 | 8개 텍스트 추출, AI 참고 조각 476개, 제약 후보 17개 |
| 자체 합성 | 프로젝트 제작 | 5개 가상 사업장, 84명, 기준 근무 배정 1,680건, 별도 순환 배정 1,400건 |

주의: CMS는 시작·종료 시각이 없어 교대 유형을 추정하지 않는다. 해시 대체키는 익명성 인증이 아니다. MatchRN 구간은 순근로시간이나 동일인 식별 근거가 아니다. UCI는 결근 위험 확률의 분모가 없으며 개인 건강 특성을 제외한다. 한국남동발전 달력은 개인별 실적이 아니다. 인사책 비공개 셀을 복원하지 않는다. ARP는 실제 기록이 아니며 한국 노동법 검증 데이터가 아니다.

## 2. 전체 원본 출처 및 추적 정보

아래 URL과 SHA-256은 ZIP의 `external/source_manifest.json` 및 `rules/regulation_manifest.json`에서 옮겼다. SHA-256은 원본 파일의 해시이며 전처리본 해시가 아니다. 원본 파일은 별도 보관한다.

### S01. CMS PBJ 2025 Q3

- 원본: `PBJ_employeedetail_CY2025Q3.zip`
- 출처: https://catalog.data.gov/dataset/payroll-based-journal-employee-detail-nursing-home-staffing-2025-07-01
- 분류: actual
- 원본 manifest 이용조건: VERIFY source terms
- SHA-256: `8044485e43408278378e498804961e1f30fd86cc725dcb414704985e5830b1fa`
- 원본 manifest 비고: First 100000 data rows, not full population. Daily hours, not shift times.

### S02. MatchRN 2018

- 원본: `Nurse_shift_staffing_workloadMatchRN_2018.csv`
- 출처: https://zenodo.org/records/15248072
- 분류: actual survey
- 원본 manifest 이용조건: CC BY-NC 4.0
- SHA-256: `de2c6cd5c23713d24be1ec945ba54ae5d0f0ba864b27c8282ad04e1054ee1c34`
- 원본 manifest 비고: Survey rows are not proven employee identities. Recorded timestamps are kept as supplied; collection year 2018. Noncommercial only.

### S03. MatchRN supporting metadata

- 원본: `Nurse_shift_staffing_workloadMatchRN_2018_Codebook.xlsx`
- 출처: https://zenodo.org/records/15248072
- 분류: metadata
- 원본 manifest 이용조건: CC BY-NC 4.0
- SHA-256: `dcdc49db23f80f1c82dcd29d74f1d5945b03c5fae54d6995d0646935d6e90160`
- 원본 manifest 비고: Original companion file; retained by user, not duplicated.

### S04. MatchRN supporting metadata

- 원본: `Nurse_shift_staffing_workload_MatchRN_Readme.rtf`
- 출처: https://zenodo.org/records/15248072
- 분류: metadata
- 원본 manifest 이용조건: CC BY-NC 4.0
- SHA-256: `3a5b777ed7a4f4a73f6b66edae5f946868a459ec7141c1660744717f4d8da7ad`
- 원본 manifest 비고: Original companion file; retained by user, not duplicated.

### S05. UCI Absenteeism at work

- 원본: `absenteeism+at+work.zip`
- 출처: https://archive.ics.uci.edu/dataset/445/absenteeism
- 분류: actual
- 원본 manifest 이용조건: CC BY 4.0 (verify before publish)
- SHA-256: `89ecdfed5f107bb97015c335b1d812d7ecbe86e601a23b56516967d8657e53c4`
- 원본 manifest 비고: Aggregate event duration only; no personal or health features exported.

### S06. KOEN shift attendance calendar

- 원본: `한국남동발전㈜_교대근무 근태정보_20251126.csv`
- 출처: https://www.data.go.kr/data/15154470/fileData.do
- 분류: actual public calendar
- 원본 manifest 이용조건: VERIFY source terms
- SHA-256: `141a3ee3591aa3ab6f4c47e51e9677d69dfe7752f6d5f3fb971e0fe45bfccc90`
- 원본 manifest 비고: Codes preserved; no person-level identity, no assumed shift code map.

### S07. Insacheck leave statistics

- 원본: `insacheck-leave-2026-10.csv`
- 출처: https://insacheck.com/research/leave-2026-10
- 분류: actual aggregate
- 원본 manifest 이용조건: VERIFY source terms
- SHA-256: `05d34665c5da4faeb66490165a0badfef64bd5f9e0a29fc1484aee5feaeea5e5`
- 원본 manifest 비고: Published/suppressed cells preserved; no inferred personal records.

### S08. ARP v5 synthetic benchmark

- 원본: `ARP v5 benchmark synthetic instances, generator, e.zip`
- 출처: https://data.mendeley.com/datasets/rtg2nkbnd9/4
- 분류: external synthetic
- 원본 manifest 이용조건: CC BY 4.0
- SHA-256: `b5c923c685fd38f37ee2d561c7b5b05a54a702ef240b9c70a885e7009a517435`
- 원본 manifest 비고: All archive files inspected by hash; CSV row counts; no real data count.

### S09. Unverified staff scheduling dataset

- 원본: `staff_scheduling_dataset.csv`
- 출처: 미확인 (사용 제외)
- 분류: quarantined
- 원본 manifest 이용조건: UNKNOWN
- SHA-256: `598a202483f0fab8fe4af688e3c98f8f370c8ff009994cfa7a04e3016ac67d5b`
- 원본 manifest 비고: Do not count as real; source and rights unverified.

### S10. 근로기준법

- 원본: `근로기준법.json`
- 출처: https://www.law.go.kr/법령/근로기준법
- 분류: official legal snapshot
- 원본 manifest 이용조건: VERIFY official reuse
- SHA-256: `9ae4b92b58be3ce58e1387df8e09f0917dacf219e4aa34b3ec27294c0391c169`
- 원본 manifest 비고: Version metadata preserved; not approved as current rules.

### S11. 근로기준법 시행령

- 원본: `근로기준법_시행령.json`
- 출처: https://www.law.go.kr/법령/근로기준법시행령
- 분류: official legal snapshot
- 원본 manifest 이용조건: VERIFY official reuse
- SHA-256: `f3746f66619f75583cf79f5a1ca69e97c607ed9a469485dda4acec058bf4c3c3`
- 원본 manifest 비고: Version metadata preserved; not approved as current rules.

## 3. 실제 회사 및 기관 규정 출처

모든 규정은 해당 적용 범위 내 참고자료이며, 다른 가상 사업장에 그대로 강제 적용하지 않는다. 표·별표·각주 및 조문별 예외의 완전성 검토가 필요하다.

### R01. 기후에너지환경부 전일근무관서 교대근무에 관한 규정(기후에너지환경부훈령)(제4호)(20251104).hwp

- 출처: https://www.law.go.kr/
- 적용 범위: public sector reference; not generic company law
- 추출 파일: `rules/R01_local_text.txt` (2,381자)
- SHA-256: `c2116e0358baaa4b015edb389ae97f5a268287031ba91c3fd00a5d21f4db3bf2`
- 이용조건: 외부 재배포 전 확인 필요

### R02. 당직근무지침 개정전문.hwp

- 출처: https://www.koenergy.kr/kosep/fr/bo/board/main.do?menuCd=FN091602
- 적용 범위: KOEN only
- 추출 파일: `rules/R02_local_text.txt` (10,337자)
- SHA-256: `6f1899b2136246d1055a76a76beed14ded605068d2eb7fc312f0de1acbca6381`
- 이용조건: 외부 재배포 전 확인 필요

### R03. 비상근무규정 개정 전문.hwp

- 출처: https://www.koenergy.kr/kosep/fr/bo/board/main.do?menuCd=FN091602
- 적용 범위: KOEN only
- 추출 파일: `rules/R03_local_text.txt` (8,925자)
- SHA-256: `3e511be0cf08c03cd72b1370ad736ce86a0a7efaf3fa769daa8ddd9f5a58cf65`
- 이용조건: 외부 재배포 전 확인 필요

### R04. 유연근무제 운영지침 개정 전문.hwp

- 출처: https://www.koenergy.kr/kosep/fr/bo/board/main.do?menuCd=FN091602
- 적용 범위: KOEN only
- 추출 파일: `rules/R04_local_text.txt` (22,170자)
- SHA-256: `11d335f0041a39046d93777d4911d03e6c3791480cd308886ec2cb23f34f8e95`
- 이용조건: 외부 재배포 전 확인 필요

### R05. 인사관리규정 개정전문.hwp

- 출처: https://www.koenergy.kr/kosep/fr/bo/board/main.do?menuCd=FN091602
- 적용 범위: KOEN only
- 추출 파일: `rules/R05_local_text.txt` (79,827자)
- SHA-256: `6e69ebae94bd72c64b4a0f9477445bc850b14abddfe34fcef29cc2c6804a4186`
- 이용조건: 외부 재배포 전 확인 필요

### R06. 취업규칙 개정전문.hwp

- 출처: https://www.koenergy.kr/kosep/fr/bo/board/main.do?menuCd=FN091602
- 적용 범위: KOEN only
- 추출 파일: `rules/R06_local_text.txt` (21,803자)
- SHA-256: `a0b0ca72e2f0b075016d82c0ca02d47b100f74d2f506e979a4ac64b71814879c`
- 이용조건: 외부 재배포 전 확인 필요

### R07. 표준취업규칙(2026년, 배포).hwp

- 출처: https://www.moel.go.kr/local/daegu/info/policydata/view.do?bbs_seq=20260200740
- 적용 범위: template
- 추출 파일: `rules/R07_local_text.txt` (120,376자)
- SHA-256: `a165561be1c2c9154916825c3b05a93bd1252acaecbff29bb9153ab3f9ab53a1`
- 이용조건: 외부 재배포 전 확인 필요

### R08. 개정전문_취업관리시행세칙.hwp

- 출처: https://www.koenergy.kr/kosep/fr/bo/board/main.do?menuCd=FN091602
- 적용 범위: KOEN only
- 추출 파일: `rules/R08_local_text.txt` (8,166자)
- SHA-256: `24e85de8f413a3d03bcdf481705cd7bff03490706582b49634ff4e2b7c7668ad`
- 이용조건: 외부 재배포 전 확인 필요

한국남동발전 취업관리시행세칙은 `개정전문.zip` 내부 파일을 사용했다. 제외: 한국남동발전 임원복무규정(임원 대상), 임금피크제 직원 운영 규정(범위 외), 출처 불명 `staff_scheduling_dataset.csv`(실데이터 인정 및 seed 제외). UCI 개인 건강 관련 변수도 제외했다.

## 4. 이용조건 검토 기록

기존 v4 검토 기록 (2026-12-15):
- CMS PBJ: 공식 카탈로그는 미국 정부 저작물 이용 안내를 라이선스로 링크한다. https://catalog.data.gov/dataset/payroll-based-journal-employee-detail-nursing-home-staffing-2025-07-01 ; 공개 자료라도 개인 식별 시도 금지, 출처 명시.
- UCI Absenteeism at work: CC BY 4.0, Martiniano & Ferreira (2012), DOI 10.24432/C5X882. https://archive.ics.uci.edu/dataset/445/absenteeism%2Bat%2Bwork
- 한국남동발전 CSV: 공공데이터포털 이용허락범위 제한 없음. 코드 0157 DAY, 0158 AFTER, 0159 NIGHT, 0160 비번, 0152 W 대체근무. https://www.data.go.kr/data/15154470/fileData.do ; 명목 시간대만 추가하고 순근로/개인 식별 추정 금지.
- MatchRN: 첨부 README의 CC BY-NC 4.0 유지. 상업적 사용 금지. https://zenodo.org/records/15248072
- ARP: 첨부 LICENSE CC BY 4.0; 원본 저작자·논문 및 출처 표기. https://data.mendeley.com/datasets/rtg2nkbnd9/4
- 인사책: https://insacheck.com/research/leave-2026-10 ; 공개 집계 보존. 구체 재배포 조건 최종 확인 전 내부용.
- 사규/HWP: 공개 열람과 재배포 권한은 별개. 원문·추출 텍스트는 내부 교육 참고용, 외부 공개 보류.
- 법령 API: 별도 이용조건 확인 및 기준일별 원문 검증 필요. 인증키는 공유 파일에 포함하지 않는다.
- 출처 불명 staff_scheduling_dataset.csv: 제외 유지.

추가 표기: ARP 라이선스 원문 `external/arp_LICENSE.txt`, 저작자 및 논문은 Mendeley 원본 페이지와 원본 README 기준으로 정확히 인용할 것. UCI DOI 10.24432/C5X882 및 CC BY 4.0, MatchRN CC BY-NC 4.0. 원본 페이지에서 저자명·권리조건 확인 후 공개 배포한다. 공개 접근 가능하다는 이유만으로 재배포 가능하다고 보지 않는다.

## 5. 가상 회사 데이터

기간 2027-01-04~2027-01-31, 28일. 사용자 89명(직원 84명, 관리자 5명). 가상 회사·직원·계약·휴가·선호·동의 기록은 프로젝트 자체 합성이다.

| 사업장 | 유형 | 직원 | 기준 배정 | 수요 | 적용 범위 |
|---|---|---:|---:|---:|---|
| A | 일반 서비스 2교대 | 14 | 280 | 112 | MVP |
| B | 제조 3교대 | 21 | 420 | 168 | EXTENDED_NIGHT |
| C | 의료 3교대 | 21 | 420 | 168 | EXTENDED_NIGHT_SKILL |
| D | 고객지원센터 | 14 | 280 | 112 | MVP |
| E | 단시간근로 혼합 | 14 | 280 | 112 | MVP |
| 합계 | | 84 | 1,680 | 672 | |

- 일반 순근로 7시간/주 35시간, E 일부 3.5시간/주 17.5시간. 휴게 분산, 고정 주휴일, C 자격 조건 포함. B/C는 야간·자정 종료 확장 범위이며 임금 및 법적 특례 미검증.
- 기준표와 수작업 교환 후보는 AI·CP-SAT 산출물이 아니다. 순환표 A~D 1,400건은 별도 실험 입력이며 기존 DB와 중복 삽입하지 않는다. 실험용 11시간 휴식 조건은 모든 근로자에 대한 법적 의무가 아니다.
- 일반 시나리오 30+35=65개, 소규모 완전탐색 4개. 동시 휴가, 복수 결근, 연차 부족, 승인 휴가 충돌, 취소, revision 충돌, 수요 증가를 포함한다. 기대 결과와 실제 엔진 실행은 구분한다.

## 6. DB 입력용 데이터 수량

전체 패키지 기준 JSON 레코드 수. CSV는 동일 테이블의 별도 표현이며 두 번 적재하지 않는다.

| 테이블 | 건수 |
|---|---:|
| `users` | 89 |
| `workplace` | 5 |
| `membership` | 89 |
| `dataset` | 8 |
| `source_scenario` | 1,558 |
| `employee` | 84 |
| `employment_contract` | 84 |
| `law_version` | 0 |
| `company_policy` | 5 |
| `constraint_rule` | 60 |
| `shift_type` | 24 |
| `staffing_demand` | 672 |
| `work_preference` | 84 |
| `leave_grant` | 89 |
| `leave_request` | 10 |
| `leave_transaction` | 5 |
| `leave_review` | 5 |
| `schedule` | 5 |
| `schedule_version` | 5 |
| `shift_assignment` | 1,680 |
| `adjustment_request` | 10 |
| `adjustment_proposal` | 5 |
| `assignment_change` | 20 |
| `employee_consent` | 10 |
| `post` | 5 |
| `comment` | 5 |
| **합계 (26개 테이블)** | **4,616** |

`source_scenario` 1,558건 중 실제 CMS 일별 기록 1,000건을 seed에 포함한다. 공식 요구사항인 실제 핵심 데이터 500건 이상은 Django 로딩 및 서비스 활용을 검증하고 강사 인정 범위를 확인한 후 확정한다. `law_version` 0건은 의도된 안전 처리이다. 가상 전용 ZIP은 외부 출처 레코드를 제외한 3,050개 JSON 레코드이며 일부 빈 테이블 JSON은 제공하지 않는다.

## 7. 파일 구조 및 사용법

| 경로 | 설명 |
|---|---|
| `external/source_manifest.json` | 외부 원본 URL·해시·분류 |
| `external/cms_sample_rows.csv`, `cms_employee_day.csv`, `cms_job_duration_summary.csv` | 표본 행·일별 합산·직무별 집계 |
| `external/matchrn_intervals.csv` | 근무시간 구간 |
| `external/uci_absence_duration_distribution.csv` | 결근시간 분포 |
| `external/koen_calendar.csv`, `koen_calendar_decoded.csv` | 교대 달력·명목 코드 변환 |
| `external/insacheck_leave.csv` | 휴가 통계 |
| `external/arp_*.csv`, `arp_LICENSE.txt` | 외부 합성 벤치마크 및 라이선스 |
| `rules/regulation_manifest.json`, `R01~R08_local_text.txt` | 실제 규정 출처 및 텍스트 |
| `rules/law_articles_review_required.json`, `law_version_review_seed.json` | 법령 검토 후보 |
| `rules/ai_reference_chunks.json`, `reference_rule_candidates.json` | AI 검색 조각 및 규칙 후보 |
| `synthetic/` | 가상 규정, 메타데이터 및 기본 테스트 |
| `db/` | 26개 테이블 기준 JSON/CSV 및 SQL |
| `experiments/rotating_rosters.json` | 순환표 |
| `experiments/event_scenarios.json` | 신규 이벤트 시나리오 |
| `experiments/tiny_oracle.json` | 완전탐색 정답, Greedy, 파레토 비교 |
| `api/` | API 계약 초안, 요청 및 모의 응답 |
| `validation/` | 기존 검증 결과 및 이용조건 |
| `prepare.py`, `enhance_v4.py` | 전처리·보완 스크립트 |
| `make_django_fixture.py` | 모델에 맞춘 fixture 변환 스크립트 |

원본 전체 재현은 동일 파일명으로 원본을 모은 뒤 전체 ZIP을 해제하여 실행한다.

```powershell
python -m pip install -r requirements.txt
python prepare.py "C:\path\to\original_files"
python enhance_v4.py "C:\path\to\original_files"
```

별도 빈 테스트 DB에서만 `schema_reference.sql`과 `seed_demo_only.sql` 또는 `seed_mysql.sql` 중 하나를 사용한다. Django migrations로 만든 DB에는 참조 DDL을 직접 실행하지 않는다. 실제 모델 생성 후 `make_django_fixture.py` 매핑, `ROSTER_DATA_DIR` 및 `ROSTER_FIXTURE_MODE` 설정(기본 demo, 내부 full은 local_full), `loaddata` 검증을 진행한다. 테스트 계정 비밀번호 `!`는 로그인 불가 상태이므로 별도로 안전하게 설정한다.

## 8. 법령 관리

공식 API: https://open.law.go.kr/ ; 검색 `https://www.law.go.kr/DRF/lawSearch.do`, 본문 `https://www.law.go.kr/DRF/lawService.do`. 근로기준법 ID 001872, 시행령 ID 003058. 인증키는 `LAW_API_OC` 환경변수로 관리한다.

첨부 근로기준법 본문 기본 시행일 2027-06-10, 제54조 별도 시행일 2026-12-10, 시행령 2026-12-08. 근무일 기준 유효한 법령과 부칙을 재조회하여 검증하고 승인된 제약만 활성화한다. AI 생성 초안은 자동 적용하지 않는다. 미검증 시 `demo_only=true`에서만 계산하며 운영 확정을 막는다.

## 9. 검증 범위와 남은 작업

기존 `validation/v4_audit.json`, `report.json`, `baseline_validation.json`에 기록된 결과: v3 재생성(보고서 외 일치), 원본 11개 해시 대조, CMS 집계, MatchRN 구간, KOEN 대조, UCI 집계, SQLite 외래키, 기준 및 순환표 독립 검사 통과. 이번 공유 문서 작성에서는 ZIP CRC, 내부 JSON 레코드 수, manifest 및 보고서 확인을 별도로 수행했다. 전처리 및 solver를 이번 작성 시 다시 실행한 것은 아니다.

미완료: 현재 시행 법령 검증·규칙 승인, HWP 표/별표/각주 원본 대조, 일부 이용조건 및 저자 표기 최종 확인, CMS 전체 원본 전량 처리(현재 표본), 실제 MySQL·Django 로딩, 실제 CP-SAT 및 AI 실행, 실제 서비스 500건 활용, 민감도·강건성 실험. 본 데이터는 교육용 개발 기준이며 법률 준수 인증이 아니다.

## 10. 배포 파일 식별

- `교대근무표_전체데이터_팀내부용_v4.zip`: 113개 파일, CRC 검사 통과, SHA-256 `2ac47c773264554539ffbc06c4e75c389760adf38a55404f21ec107105c6ad41`
- `교대근무표_가상데이터_GitLab용_v4.zip`: 66개 파일, CRC 검사 통과, SHA-256 `1527fe19b5252328ff5062442772ef0aa05562bf57787fe7ee08219b688ac2c9`
