import { api } from './api'

// 기간의 공휴일(법정 공휴일 + 사업장 휴일)을 { 날짜: 이름 }으로 가져온다.
// 표시용이므로 조회에 실패해도 화면은 공휴일 없이 그대로 보여준다.
export async function holidayMap(base, start, end) {
  if (!start || !end || end < start) return {}
  try {
    const { data } = await api.get(base + 'holidays/', { params: { start, end } })
    const map = {}
    for (const h of data) map[h.date] = map[h.date] ? map[h.date] + ' · ' + h.name : h.name
    return map
  } catch {
    return {}
  }
}
