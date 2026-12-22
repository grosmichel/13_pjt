<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { formatDuration } from '../duration'
import { holidayMap } from '../holidays'
const props = defineProps({
  assignments: Array,
  people: Array,
  shifts: Array,
  demands: Array,
  start: String,
  end: String,
  base: String,
})
const focus = ref(props.start),
  mode = ref('month'),
  person = ref(null),
  shiftFilter = ref(null)
const grid = ref(null)
let resizeObserver
const iso = (date) => date.toISOString().slice(0, 10)
function setFocus(day) {
  focus.value = !day || day < props.start ? props.start : day > props.end ? props.end : day
}
function shiftDate(date, n) {
  const value = new Date(date)
  value.setUTCDate(value.getUTCDate() + n)
  return iso(value)
}
function move(direction) {
  if (mode.value === 'week') setFocus(shiftDate(days.value[0], 7 * direction))
  else {
    const first = new Date(focus.value.slice(0, 7) + '-01')
    first.setUTCMonth(first.getUTCMonth() + direction)
    setFocus(iso(first))
  }
}
function changeFocus(event) {
  setFocus(event.target.value)
  event.target.value = focus.value
}
function showFocus() {
  const region = grid.value
  const cell = region?.querySelector('[data-day="' + focus.value + '"]')
  if (!cell) return
  const start = region.querySelector('thead th').getBoundingClientRect().right
  const end = region.getBoundingClientRect().right
  const date = cell.getBoundingClientRect()
  if (date.left < start - 1 || date.right > end) region.scrollLeft += date.left - start
}
watch([focus, mode], showFocus, { flush: 'post' })
onMounted(() => {
  resizeObserver = new ResizeObserver(showFocus)
  resizeObserver.observe(grid.value)
})
onBeforeUnmount(() => resizeObserver?.disconnect())
// 월간은 근무표 기간 전체(최대 31일)를, 주간은 기준일이 속한 주를 보여 준다.
const days = computed(() => {
  if (mode.value === 'month') {
    const count = (Date.parse(props.end) - Date.parse(props.start)) / 86400000 + 1
    return Array.from({ length: count }, (_, n) => shiftDate(props.start, n))
  }
  const day = focus.value || props.start
  const first = shiftDate(day, -((new Date(day).getUTCDay() + 6) % 7))
  return Array.from({ length: 7 }, (_, n) => shiftDate(first, n))
})
const table = computed(() => {
  const cells = new Map(props.assignments.map((a) => [a.employee_id + '-' + a.work_date, a]))
  return props.people
    .filter((p) => !person.value || person.value === p.id)
    .map((p) => {
      const shifts = days.value.map((d) => {
        const row = cells.get(p.id + '-' + d)
        return !shiftFilter.value || row?.shift_id === shiftFilter.value ? row : undefined
      })
      return {
        id: p.id,
        name: p.name,
        shifts,
        total: shifts.reduce((t, a) => t + (a && !a.leave_conflict ? a.minutes : 0), 0),
      }
    })
})
const dailyCounts = computed(() => days.value.map((_, index) =>
  table.value.filter((row) => row.shifts[index] && !row.shifts[index].leave_conflict).length,
))
const shortages = computed(() => {
  const counts = new Map()
  const missing = new Map()
  for (const assignment of props.assignments) {
    if (assignment.leave_conflict) continue
    const key = assignment.work_date + '|' + assignment.shift_id
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  for (const demand of props.demands) {
    if (shiftFilter.value && demand.shift_id !== shiftFilter.value) continue
    const actual = counts.get(demand.work_date + '|' + demand.shift_id) || 0
    const gap = Math.max(0, demand.minimum_staff - actual)
    if (gap) missing.set(demand.work_date, (missing.get(demand.work_date) || 0) + gap)
  }
  return missing
})
const within = (day) => day >= props.start && day <= props.end
const dayName = (date) => '일월화수목금토'[new Date(date).getUTCDay()]
// 공휴일(법정·사업장)은 주말과 같은 배경으로 구분하고 날짜를 빨갛게 표시한다.
const holidays = ref({})
watch(
  () => [props.base, props.start, props.end],
  async ([base, start, end]) => {
    holidays.value = base ? await holidayMap(base, start, end) : {}
  },
  { immediate: true },
)
const holidayNotes = computed(() =>
  days.value.filter((d) => holidays.value[d]).map((d) => Number(d.slice(5, 7)) + '/' + Number(d.slice(8)) + ' ' + holidays.value[d]),
)
const weekend = (date) => [0, 6].includes(new Date(date).getUTCDay()) || !!holidays.value[date]
// 날짜 머리글: 일(숫자)만 쓰고, 기간 첫날과 매월 1일에는 월을 붙인다.
const dayLabel = (date, index) =>
  index === 0 || date.endsWith('-01') ? Number(date.slice(5, 7)) + '/' + Number(date.slice(8)) : Number(date.slice(8))
const palette = ['blue', 'green', 'amber', 'violet', 'red', 'cyan']
function shiftColors(id) {
  const tone = palette[(id - 1) % palette.length]
  return { backgroundColor: 'var(--' + tone + '-soft)', color: 'var(--' + tone + '-ink)' }
}
</script>
<template>
  <article class="card stack schedule-grid">
    <div class="row grid-heading">
      <h2>근무 배정</h2>
      <div class="segments push">
        <button :aria-pressed="mode === 'week'" :class="{ secondary: mode !== 'week' }" @click="mode = 'week'">주간</button>
        <button :aria-pressed="mode === 'month'" :class="{ secondary: mode !== 'month' }" @click="mode = 'month'">월간</button>
      </div>
    </div>
    <div class="row grid-toolbar">
      <div v-if="mode === 'week'" class="row date-navigation">
        <button class="secondary" :disabled="days[0] <= start || !focus" @click="move(-1)">이전</button>
        <input aria-label="기준일" type="date" :value="focus" :min="start" :max="end" @change="changeFocus" />
        <button class="secondary" :disabled="days.at(-1) >= end || !focus" @click="move(1)">다음</button>
      </div>
      <div class="row grid-filters push">
        <select v-if="people.length > 1" v-model="person" aria-label="직원 보기">
          <option :value="null">전체 직원</option>
          <option v-for="p in people" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
        <select v-model="shiftFilter" aria-label="교대 보기">
          <option :value="null">전체 교대</option>
          <option v-for="shift in shifts" :key="shift.id" :value="shift.id">{{ shift.code }}</option>
        </select>
      </div>
    </div>
    <div ref="grid" class="scroll" tabindex="0" role="region" aria-label="직원별 근무 배정표">
      <table :class="{ compact: mode === 'month' }">
        <thead>
          <tr>
            <th scope="col">직원</th>
            <th v-for="(d, i) in days" :key="d" scope="col" :data-day="d" :class="{ weekend: weekend(d), holiday: holidays[d] }"
              :title="holidays[d]" :aria-label="d + ' ' + dayName(d) + (holidays[d] ? ' ' + holidays[d] : '')">
              {{ dayLabel(d, i) }}<small>{{ dayName(d) }}</small>
            </th>
            <th scope="col">근로시간</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">배정 인원</th>
            <td v-for="(count, index) in dailyCounts" :key="days[index]" :class="{ weekend: weekend(days[index]) }">
              {{ within(days[index]) ? count : '' }}
              <small v-if="within(days[index]) && shortages.has(days[index])" class="warn">
                -{{ shortages.get(days[index]) }}
              </small>
            </td>
            <td></td>
          </tr>
          <tr v-for="p in table" :key="p.id">
            <th scope="row">{{ p.name }}</th>
            <td v-for="(a, i) in p.shifts" :key="days[i]" :class="{ weekend: weekend(days[i]) }">
              <span v-if="a?.leave_conflict" class="warn" title="승인 휴가와 충돌">휴가</span>
              <span v-else-if="a" class="chip" :style="shiftColors(a.shift_id)">{{
                a.code
              }}</span>
              <small v-else>{{ within(days[i]) ? '—' : '' }}</small>
            </td>
            <td>
              <strong>{{ formatDuration(p.total) }}</strong>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="row">
      <span v-for="s in shifts" :key="s.id" class="chip" :style="shiftColors(s.id)"
        >{{ s.code }} · {{ s.start_time.slice(0, 5) }}~{{ s.cross_midnight ? '익일 ' : ''
        }}{{ s.end_time.slice(0, 5) }} · {{ formatDuration(s.working_minutes) }}</span
      >
    </div>
    <p class="muted">
      {{ start }} ~ {{ end }} · — 배정 없음 · 배정 인원 아래 빨간 숫자는 최소 인원 부족 ·
      <template v-if="holidayNotes.length">빨간 날짜는 공휴일({{ holidayNotes.join(', ') }}) · </template>근로시간은 표시 기간에 시작한 교대 기준이며 승인 휴가와 충돌한 교대는 제외합니다.
    </p>
  </article>
</template>
<style scoped>
.schedule-grid { gap: 12px; }
.grid-toolbar {
  justify-content: space-between;
  align-items: stretch;
  background: var(--raised);
  border-radius: 10px;
  padding: 9px;
}
.date-navigation, .grid-filters { gap: 6px; }
.grid-filters select { max-width: 210px; }
.date-navigation input { max-width: 155px; }
th:first-child {
  position: sticky;
  left: 0;
  z-index: 1;
}
thead th:first-child {
  z-index: 2;
}
tbody th {
  background: var(--panel);
}
thead th:not(:first-child) {
  text-align: center;
}
td {
  text-align: center;
}
th small {
  display: block;
  font-size: 11px;
  font-weight: 500;
}
.weekend {
  background: color-mix(in srgb, var(--primary) 9%, var(--panel));
}
thead th.holiday {
  color: var(--red-ink);
}
thead th.weekend {
  background: color-mix(in srgb, var(--primary) 14%, var(--raised));
}
/* 월간: 한 화면에 더 많은 날짜가 보이도록 칸을 좁힌다. */
.compact :is(td, th):not(:first-child):not(:last-child) {
  padding: 6px 3px;
  min-width: 38px;
}
.compact .chip,
.compact .warn {
  padding: 4px 5px;
  font-size: 12px;
}
.compact small.warn {
  display: block;
  padding: 0;
  margin-top: 2px;
}
.chip,
.warn {
  border-radius: 6px;
  padding: 6px 10px;
  display: inline-block;
  font-size: 13px;
  font-weight: 600;
}
@media (max-width: 480px) {
  .grid-toolbar :is(button, select, input) { padding-inline: 7px; font-size: 13px; }
  .grid-filters select { max-width: 175px; }
}
</style>
