<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, explain } from '../api'
import { formatDuration } from '../duration'

const props = defineProps({ base: String })
const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date())
const firstOfMonth = (day) => day.slice(0, 7) + '-01'
const iso = (day) => day.toISOString().slice(0, 10)
const month = ref(firstOfMonth(today()))
const selected = ref(today())
const seoulToday = ref(today())
const result = ref(null)
const busy = ref(false)
const error = ref('')
let pending
let timer

function move(offset) {
  const next = new Date(month.value)
  next.setUTCMonth(next.getUTCMonth() + offset)
  if (next.getUTCFullYear() < 1001 || next.getUTCFullYear() > 9998) return
  selected.value = month.value = iso(next)
}
function goToday() {
  selected.value = today()
  month.value = firstOfMonth(selected.value)
}
async function refresh() {
  pending?.abort()
  const controller = new AbortController()
  pending = controller
  busy.value = true
  error.value = ''
  seoulToday.value = today()
  try {
    const { data } = await api.get(props.base + 'my-calendar/', {
      params: { month: month.value }, signal: controller.signal,
    })
    if (!controller.signal.aborted) result.value = data
  } catch (cause) {
    if (!controller.signal.aborted) {
      if ([401, 403, 404].includes(cause.response?.status)) result.value = null
      error.value = explain(cause)
    }
  } finally {
    if (!controller.signal.aborted) {
      pending = null
      busy.value = false
    }
  }
}
function checkVisible() {
  if (!document.hidden && !pending) refresh()
}
watch(month, () => {
  result.value = null
  refresh()
})
watch(() => props.base, () => {
  result.value = null
  refresh()
})
onMounted(() => {
  refresh()
  timer = window.setInterval(checkVisible, 30000)
  document.addEventListener('visibilitychange', checkVisible)
  window.addEventListener('focus', checkVisible)
  window.addEventListener('online', checkVisible)
})
onBeforeUnmount(() => {
  pending?.abort()
  window.clearInterval(timer)
  document.removeEventListener('visibilitychange', checkVisible)
  window.removeEventListener('focus', checkVisible)
  window.removeEventListener('online', checkVisible)
})

const days = computed(() => {
  const start = new Date(month.value)
  const offset = (start.getUTCDay() + 6) % 7
  const next = new Date(start)
  next.setUTCMonth(next.getUTCMonth() + 1)
  const length = (next - start) / 86400000
  const assignments = new Map(result.value?.assignments.map((a) => [a.work_date, a]))
  const shifts = new Map(result.value?.shifts.map((s) => [s.id, s]))
  const changedDates = new Set(result.value?.changed_dates)
  return [
    ...Array(offset).fill(null),
    ...Array.from({ length }, (_, index) => {
      const date = iso(new Date(start.getTime() + index * 86400000))
      const from = Date.parse(date + 'T00:00:00+09:00')
      const until = from + 86400000
      const dayLeaves = (result.value?.leaves || []).filter(
        (l) => Date.parse(l.start_at) < until && Date.parse(l.end_at) > from,
      )
      const assignment = assignments.get(date)
      const covered = result.value?.periods.some((p) => p.start <= date && date <= p.end)
      const shift = shifts.get(assignment?.shift_id)
      const label = assignment?.leave_conflict ? '휴가 충돌' : assignment?.code ||
        (dayLeaves.some((l) => l.status === 'approved') ? '승인 휴가' :
          covered ? '휴무' : result.value ? '미확정' : '—')
      let tone = covered ? 'off' : 'empty'
      if (label === '승인 휴가') tone = 'leave'
      if (assignment) {
        tone = shift?.cross_midnight ? 'night' : (shift?.start_time >= '12:00' ? 'evening' : 'work')
      }
      if (assignment?.leave_conflict) tone = 'conflict'
      return { date, number: index + 1, assignment, shift, dayLeaves, label, tone, changed: changedDates.has(date) }
    }),
  ]
})
const detail = computed(() => days.value.find((day) => day?.date === selected.value))
const todayShift = computed(() => days.value.find((day) => day?.date === seoulToday.value))
function hours(shift) {
  return shift.start_time.slice(0, 5) + ' ~ ' +
    (shift.cross_midnight ? '익일 ' : '') + shift.end_time.slice(0, 5)
}
const seoulTime = new Intl.DateTimeFormat('ko-KR', {
  timeZone: 'Asia/Seoul', dateStyle: 'medium', timeStyle: 'short',
})
</script>

<template>
  <section class="card stack">
    <section v-if="todayShift && result" class="today-shift">
      <div>
        <h2>오늘의 근무</h2>
        <p v-if="todayShift.changed" class="muted">확정 후 변경</p>
      </div>
      <div v-if="todayShift.shift && !todayShift.assignment.leave_conflict">
        <strong>{{ hours(todayShift.shift) }}</strong>
        <p>{{ todayShift.shift.code }} · 휴게 {{ formatDuration(todayShift.shift.break_minutes) }}<span v-if="todayShift.assignment.demo_only"> · 실험용 배정</span></p>
      </div>
      <strong v-else>{{ todayShift.label }}</strong>
    </section>
    <div class="row calendar-toolbar">
      <h2>{{ month.slice(0, 4) }}년 {{ Number(month.slice(5, 7)) }}월</h2>
      <div class="row push">
        <button class="secondary" @click="move(-1)">이전 달</button>
        <button class="secondary" @click="goToday">오늘</button>
        <button class="secondary" @click="move(1)">다음 달</button>
      </div>
    </div>
    <p v-if="busy && !result" class="muted" role="status">확정 근무표 확인 중…</p>
    <div v-if="error" class="warn">
      {{ result ? '최신 배정을 불러오지 못해 이전 조회 결과를 표시합니다.' : error }}
      <button class="secondary" @click="refresh">재시도</button>
    </div>
    <div class="calendar-layout">
      <div>
        <div class="personal-calendar" aria-label="개인 월간 달력">
          <b v-for="name in '월화수목금토일'" :key="name" class="day-heading">{{ name }}</b>
          <template v-for="(day, index) in days" :key="day?.date || index">
            <button v-if="day" class="calendar-day" :aria-pressed="selected === day.date"
              :aria-current="day.date === seoulToday ? 'date' : undefined"
              :aria-description="day.changed ? '이전 확정표에서 변경됨' : undefined"
              :aria-label="day.date + ' ' + day.label" @click="selected = day.date">
              <b>{{ day.number }}<span v-if="day.changed" class="change-dot" aria-hidden="true"></span></b>
              <span class="day-label" :class="day.tone">{{ day.tone === 'empty' ? '—' : day.label }}</span>
            </button>
            <div v-else class="calendar-blank" aria-hidden="true"></div>
          </template>
        </div>
        <p v-if="result && days.some((day) => day?.tone === 'empty')" class="muted calendar-key">— 미확정</p>
      </div>
      <section v-if="detail && result" class="stack day-detail" aria-label="선택한 날짜 상세">
        <div>
          <p class="muted">{{ detail.date }}</p>
          <h3>{{ detail.label }} <small v-if="detail.changed">변경됨</small></h3>
        </div>
        <template v-if="detail.shift">
          <p class="shift-hours">{{ detail.shift.code }} · {{ hours(detail.shift) }}</p>
          <p class="muted">근로 {{ formatDuration(detail.assignment.minutes) }} · 휴게 {{ formatDuration(detail.shift.break_minutes) }}<span v-if="detail.assignment.demo_only"> · 실험용 배정</span></p>
        </template>
        <p v-if="detail.assignment?.needs_repair" class="warn">재조율이 필요한 근무표입니다.</p>
        <p v-for="l in detail.dayLeaves" :key="l.start_at + l.end_at + l.status">
          {{ l.status === 'approved' ? '승인 휴가' : '승인 대기 휴가' }} ·
          {{ seoulTime.format(new Date(l.start_at)) }} ~ {{ seoulTime.format(new Date(l.end_at)) }}
        </p>
      </section>
    </div>
  </section>
</template>

<style scoped>
.today-shift {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 24px;
  padding: 13px 16px;
  border-radius: 8px;
  background: var(--accent-panel);
}
.today-shift h2 { font-size: 15px; }
.today-shift strong { font-size: 20px; font-variant-numeric: tabular-nums; }
.today-shift p { font-size: 13px; }
.personal-calendar {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: clamp(2px, 1vw, 8px);
}
.calendar-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(180px, 24%);
  align-items: start;
  gap: 18px;
}
.day-heading {
  text-align: center;
  color: var(--muted);
  padding-bottom: 5px;
  font-size: 13px;
}
.day-heading:nth-child(6) { color: var(--blue); }
.day-heading:nth-child(7) { color: var(--red-ink); }
.calendar-blank { border-radius: 8px; background: var(--raised); }
.calendar-day {
  display: grid;
  justify-content: stretch;
  align-content: start;
  gap: 4px;
  min-width: 0;
  min-height: clamp(55px, 5.1vw, 77px);
  padding: clamp(3px, 1vw, 10px);
  color: var(--navy);
  background: var(--inset);
  border: 1px solid var(--line);
  font-size: clamp(11px, 1.3vw, 14px);
  white-space: normal;
  overflow-wrap: anywhere;
}
.calendar-day:hover { background: var(--hover); filter: none; }
.calendar-day[aria-pressed='true'] { border-color: var(--focus); box-shadow: inset 0 0 0 1px var(--focus); background: var(--blue-soft); }
.calendar-day[aria-current='date'] b { color: var(--blue); text-decoration: underline; }
.calendar-day > b { justify-self: start; }
.change-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-left: 4px;
  border-radius: 50%;
  background: var(--violet-ink);
}
.day-label { justify-self: start; border-radius: 5px; padding: 1px clamp(2px, .6vw, 7px); text-align: left; }
.day-label.work { background: var(--blue-soft); color: var(--blue-ink); }
.day-label.evening { background: var(--amber-soft); color: var(--amber-ink); }
.day-label.night { background: var(--violet-soft); color: var(--violet-ink); }
.day-label.leave { background: var(--green-soft); color: var(--green-ink); }
.day-label.conflict { background: var(--amber-soft); color: var(--amber-ink); }
.day-label.off { background: var(--raised); color: var(--muted); }
.day-label.empty { color: var(--muted); font-weight: 500; }
.calendar-key { margin-top: 8px; font-size: 12px; }
.day-detail {
  background: var(--raised);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 15px;
  gap: 8px;
}
.shift-hours { font-weight: 700; font-variant-numeric: tabular-nums; }
@media (max-width: 1100px) {
  .calendar-layout { grid-template-columns: minmax(0, 1fr); gap: 12px; }
}
@media (max-width: 540px) {
  .calendar-toolbar .push { margin-left: 0; gap: 6px; }
  .calendar-toolbar button { padding-inline: 10px; }
  .calendar-day { border-radius: 6px; }
}
</style>
