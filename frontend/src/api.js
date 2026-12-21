import axios from 'axios'
import { fields } from './records'
export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1/',
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFToken',
  timeout: 60000,
})

export async function list(url, params = {}) {
  const rows = []
  let page = 1
  while (true) {
    const { data } = await api.get(url, { params: { ...params, page: page++, page_size: 100 } })
    if (Array.isArray(data)) return data
    rows.push(...data.results)
    if (!data.next) return rows
  }
}

const fieldLabels = {
  ...Object.fromEntries(
    Object.values(fields)
      .flat()
      .map(([k, v]) => [k, v.split(' (')[0]]),
  ),
  username: '아이디',
  password: '비밀번호',
  password_confirm: '비밀번호 확인',
  email: '이메일',
  working_minutes: '근로분',
  start_at: '시작',
  end_at: '종료',
  start_date: '시작일',
  end_date: '종료일',
  provisional_shifts: '예상 교대',
  granted_minutes: '부여량',
  reason: '처리 사유',
  non_field_errors: '',
  detail: '',
}

// DRF가 반환하는 필드별 오류와 여러 행의 오류를 같은 방식으로 표시한다.
function messages(value, key = '') {
  if (Array.isArray(value)) return value.flatMap((item) => messages(item, key))
  if (value && typeof value === 'object')
    return Object.entries(value).flatMap(([field, v]) => messages(v, field))
  return value ? [[fieldLabels[key] ?? key, String(value)].filter(Boolean).join(' · ')] : []
}
export function explain(err) {
  const { status, data } = err.response || {}
  if (err.code === 'ECONNABORTED')
    return '응답 시간이 길어지고 있습니다. 다시 요청하기 전에 처리 결과를 확인하세요.'
  if (err.code === 'ERR_NETWORK')
    return '서버에 연결할 수 없습니다. 연결 상태를 확인하고 다시 시도하세요.'
  const hint = {
    403: '권한 또는 로그인 상태를 확인하세요.',
    409: '최신 상태를 확인한 뒤 다시 시도하세요.',
  }
  const detail = messages(data?.details)
  const reason = data?.message || data?.detail || err.message
  return [...new Set([reason, ...detail, hint[status]].filter(Boolean))].slice(0, 5).join(' ')
}
