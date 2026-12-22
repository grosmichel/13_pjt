# 법령 변수 검토와 계산 계약

법령 원문은 Django가 법제처의 시행일 기준 목록과 본문 API에서 받는다. 현행·연혁·시행 예정 버전을 시행일과 일련번호로 조회한다. 대상 조문이 빠지면 전체 동기화의 최신성 확인을 실패 처리한다. 별표 원문이 응답에 없으면 공개 링크와 미확인 상태를 보존한다. [목록 API](https://open.law.go.kr/LSO/openApi/guideResult.do?htmlName=lsEfYdListGuide) · [본문 API](https://open.law.go.kr/LSO/openApi/guideResult.do?htmlName=lsEfYdInfoGuide)

시행일 기준 본문 API가 미신청으로 응답하면 같은 일련번호로 공포일 기준 본문 API를 조회한다. 법령 ID, 시행일 및 공포일이 시행일 기준 목록의 대상과 일치할 때 해당 본문에 기존 조문 검증을 적용한다. 날짜가 다르면 동기화를 실패 처리하며 화면과 수집 이력에 두 날짜를 표시한다. [공포일 기준 본문 API](https://open.law.go.kr/LSO/openApi/guideResult.do?htmlName=lsNwInfoGuide)

| 변수 | 자료형과 단위 | 계산 계약 |
|---|---|---|
| daily_work_limit | 정수 분 | 기본 근로시간. 절대 상한과 의미가 달라 연동 대기 |
| weekly_work_limit | 정수 분 | 기본 주간 근로시간. 연장근로 반영과 별도로 합의 필요 |
| weekly_overtime_limit | 정수 분 | 기본시간 초과분 및 합의와 함께 계산 필요 |
| overtime_agreement_required | 불리언 | 합의 기록 및 적용 대상 모델 연동 대기 |
| break_rules | 근로분·휴게분의 배열 | 기존 `BREAK_MIN`의 두 구간과 일치하는 경우에만 `rules.break_tiers`에 전달 |
| weekly_rest_min_days | 정수 일 | 부여 기준·주 경계 매핑 대기 |
| weekly_rest_eligibility | 기준 시간·참조 주·출근 조건 객체 | 지급 자격과 예외 계산 대기 |
| night_work_period | 시작·종료 HH:MM 객체 | 자정 경과와 수당·실근로 계산 대기 |

모든 제안에는 원문 식별자와 근거 구절, 대상, 적용 조건, 예외가 필요하다. 휴게 규칙도 법령 검토 담당자가 승인하고, 사업장 전체에 같은 기준을 적용할 수 있는지 확인한 뒤 해당 `LawVersion`에 연결된 사업장 `BREAK_MIN`을 별도로 승인해야 한다. 예외가 있는 제안과 최신 수집 기간을 벗어나는 계산은 처리하지 않는다.

실제 엔진 요청은 기존 `mode`, `rules.break_tiers`, `law_version.id`를 사용한다. 엔진 응답에는 적용 조문이나 규칙별 적용 확인이 없다. Django는 원문 버전과 검토 ID를 초안에 저장하고 배정을 독립 검증한다. 운영 확정은 기존대로 차단된다. 향후 팀장이 응답에 적용 버전, 실제 적용 규칙, 미지원·누락 규칙 및 위반 목록을 추가하면 합의된 계약으로 별도 검증한다.

법령 수집·LLM 호출·승인은 서로 분리된 작업이다. 같은 시행일의 본문 충돌은 기존 원문을 유지하고 신규 수집본을 별도 이력에 보관한다. 일부 누락은 삭제 증거로 쓰지 않는다. 공식 삭제 목록 연동과 PDF 별표 본문 자동 해석은 남아 있다.
