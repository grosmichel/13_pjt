// 테이블·입력 폼에 동일한 표시 이름과 선택지를 사용한다.
export const titles = {
  employees: '직원',
  memberships: '사업장 소속',
  contracts: '근로계약',
  shifts: '교대',
  demands: '수요',
  preferences: '근무 요청',
  'company-policies': '회사 규정',
  availability: '반복 근무 가능 시간',
  'law-versions': '법령 원문',
}
// 자격 코드는 입력값 그대로 저장하고 화면에서만 한글 이름으로 보여준다.
export const skillNames = { general: '일반', qualified: '유자격' }
export const skillName = (code) => skillNames[code] || code
export const fields = {
  employees: [
    ['employee_code', '사번'],
    ['name', '이름'],
    ['membership_id', '소속 계정', 'memberships', null, true],
    ['skill_codes', '자격 코드 (쉼표로 구분)', 'skills', 'general'],
    ['is_active', '활성', 'bool', true],
  ],
  memberships: [
    ['user_id', '사용자 번호', 'number'],
    ['role', '역할', { employee: '직원', manager: '관리자' }, 'employee'],
    ['is_active', '활성', 'bool', true],
  ],
  contracts: [
    ['employment_type', '고용 형태', 'text', 'regular'],
    ['weekly_minutes', '주 근로 상한 (분)', 'number', 2400],
    ['effective_from', '시작일', 'date'],
    ['effective_to', '종료일', 'date', null, true],
  ],
  shifts: [
    ['code', '교대 코드'],
    ['start_time', '시작', 'time'],
    ['end_time', '종료', 'time'],
    ['break_minutes', '휴게 (분)', 'number', 0],
    ['break_start', '휴게 시작', 'time', null, true],
    ['cross_midnight', '다음 날 종료', 'bool', false],
  ],
  demands: [
    ['work_date', '근무일', 'date'],
    ['shift_id', '교대', 'shifts'],
    ['minimum_staff', '최소 인원', 'number', 1],
    ['target_staff', '목표 인원', 'number', 1],
    ['skill_requirements', '필수 자격과 인원', 'skill-needs', []],
  ],
  preferences: [
    ['employee_id', '직원', 'employees'],
    ['work_date', '근무일', 'date'],
    [
      'request_type',
      '요청 종류',
      {
        prefer_shift: '교대 선호',
        avoid_shift: '교대 회피',
        prefer_off: '휴무 선호',
        unavailable_shift: '교대 불가',
        unavailable_day: '종일 불가',
      },
      'prefer_shift',
    ],
    ['shift_id', '교대', 'shifts', null, true],
    ['weight', '가중치', 'number', 1],
    ['relaxable', '조율 가능', 'bool', true],
  ],
  availability: [
    ['employee_id', '직원', 'employees'],
    ['weekday', '요일', { 0: '월', 1: '화', 2: '수', 3: '목', 4: '금', 5: '토', 6: '일' }, 0],
    ['start_time', '가능 시작', 'time'],
    ['end_time', '가능 종료', 'time'],
    ['effective_from', '적용 시작일', 'date'],
    ['effective_to', '적용 종료일', 'date', null, true],
  ],
  'company-policies': [
    ['title', '제목'],
    ['effective_date', '시행일', 'date'],
    ['content', '규정 전문', 'long'],
  ],
  'law-versions': [
    ['law_name', '법령명'],
    ['article_number', '조문'],
    ['effective_date', '시행일'],
    ['content', '조문 전문', 'long'],
    ['source_url', '출처', 'link'],
  ],
}
