// DRF 오류 응답 → 한 줄 메시지: {detail}, {field: [..]}, [..] 모두 처리
function errorMessage(data, status) {
  if (!data) return `HTTP ${status}`
  if (typeof data === 'string') return data
  if (Array.isArray(data)) return data.map((x) => errorMessage(x, status)).join(' / ')
  if (data.detail) return errorMessage(data.detail, status)
  return Object.entries(data)
    .map(([k, v]) => (k === 'non_field_errors' ? '' : `${k}: `) + errorMessage(v, status))
    .join(' / ')
}

async function request(method, url, body) {
  const res = await fetch(`/api${url}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  })
  if (res.status === 204) return null
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const err = new Error(errorMessage(data, res.status))
    err.data = data
    err.status = res.status
    throw err
  }
  return data
}

export const api = {
  get: (url) => request('GET', url),
  post: (url, body = {}) => request('POST', url, body),
  patch: (url, body = {}) => request('PATCH', url, body),
  del: (url) => request('DELETE', url),
}

export const OBJ_LABELS = {
  C: '변경 건수', W: '가중 변경 비용', D: '목표 인원 미달', P: '선호 위반',
  F: '공평성 격차', O: '목표 초과', R: '예비 인력 부족',
}

export const STATUS_LABELS = {
  OPTIMAL: '최적', FEASIBLE: '가능해(최적 미보장)', INFEASIBLE: '불가능',
  UNKNOWN: '미결(해 없음)', UNKNOWN_WITH_FALLBACK: '시간 초과(이전 단계 해)',
  MODEL_INVALID: '입력/모델 오류', HEURISTIC_FAILED: '휴리스틱 실패', NOT_RUN: '미실행',
}
