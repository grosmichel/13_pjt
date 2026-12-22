<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { api, explain } from '../api'
import { skillName } from '../records'

// 인력 수요와 공휴일을 월 달력으로 보여준다. 수요 등록·수정·삭제는 상위 화면(Records)의 폼을 쓴다.
// 공휴일은 표시용이며 근무표 계산에는 쓰지 않는다.
const props = defineProps({
  base: String,
  demands: Array,
  shifts: Array, // [{ id, name: 'D1 · 08:00' }]
  editable: Boolean,
  busy: Boolean,
})
const emit = defineEmits(['create', 'edit', 'remove', 'select'])

const iso = (d) => d.toISOString().slice(0, 10)
const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date())
// 처음에는 오늘 이후 첫 수요가 있는 달을, 없으면 이번 달을 보여준다.
const firstMonth = () => {
  const dates = props.demands.map((d) => d.work_date).sort()
  return (dates.find((d) => d >= today) || dates.at(-1) || today).slice(0, 7)
}
const month = ref(firstMonth())
const selected = ref(null)
const holidays = ref([])
const holidayError = ref('')
const draft = ref('')
const working = ref(false)
const panel = ref(null)

const shiftCode = (id) => (props.shifts.find((s) => s.id === id)?.name || '#' + id).split(' · ')[0]
const shiftOrder = (id) => props.shifts.findIndex((s) => s.id === id)

// 일요일부터 시작하는 6주 이내의 칸. 앞뒤 달의 날짜는 흐리게 보인다.
const cells = computed(() => {
  const first = new Date(month.value + '-01T00:00:00Z')
  const start = new Date(first)
  start.setUTCDate(1 - first.getUTCDay())
  const last = new Date(first)
  last.setUTCMonth(last.getUTCMonth() + 1, 0)
  const count = Math.ceil((first.getUTCDay() + last.getUTCDate()) / 7) * 7
  return Array.from({ length: count }, (_, n) => {
    const d = new Date(start)
    d.setUTCDate(start.getUTCDate() + n)
    return iso(d)
  })
})
const byDate = computed(() => {
  const map = {}
  for (const d of props.demands) (map[d.work_date] ||= []).push(d)
  for (const rows of Object.values(map)) rows.sort((a, b) => shiftOrder(a.shift_id) - shiftOrder(b.shift_id))
  return map
})
const holidaysByDate = computed(() => {
  const map = {}
  for (const h of holidays.value) (map[h.date] ||= []).push(h)
  return map
})
const holidayName = (date) => (holidaysByDate.value[date] || []).map((h) => h.name).join(' · ')
const monthLabel = computed(() => Number(month.value.slice(0, 4)) + '년 ' + Number(month.value.slice(5)) + '월')
const monthDemandCount = computed(() => props.demands.filter((d) => d.work_date.startsWith(month.value)).length)

async function loadHolidays() {
  holidayError.value = ''
  const [first, last] = [cells.value[0], cells.value.at(-1)]
  try {
    const { data } = await api.get(props.base + 'holidays/', { params: { start: first, end: last } })
    holidays.value = data
  } catch (e) {
    holidays.value = []
    holidayError.value = '공휴일을 불러오지 못했습니다. ' + explain(e)
  }
}
watch(month, loadHolidays, { immediate: true })
// 수요가 화면보다 늦게 도착하면 수요가 있는 달로 옮긴다.
watch(() => props.demands.length, (count, before) => {
  if (count && !before) month.value = firstMonth()
})

function move(step) {
  const d = new Date(month.value + '-01T00:00:00Z')
  d.setUTCMonth(d.getUTCMonth() + step)
  month.value = iso(d).slice(0, 7)
  selected.value = null
  emit('select', null)
}
function pick(date) {
  selected.value = selected.value === date ? null : date
  emit('select', selected.value)
  draft.value = ''
  if (date.slice(0, 7) !== month.value) month.value = date.slice(0, 7)
  // 상세 표는 달력 아래에 열리므로, 화면 밖이면 그 위치로 내려 보여준다.
  if (selected.value) nextTick(() => panel.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }))
}
const weekday = (date) => new Date(date + 'T00:00:00Z').getUTCDay()
const dayTitle = (date) =>
  Number(date.slice(5, 7)) + '월 ' + Number(date.slice(8)) + '일 (' + '일월화수목금토'[weekday(date)] + ')'

async function addHoliday() {
  if (working.value) return
  working.value = true
  holidayError.value = ''
  try {
    await api.post(props.base + 'holidays/', { date: selected.value, name: draft.value })
    draft.value = ''
    await loadHolidays()
  } catch (e) {
    holidayError.value = explain(e)
  } finally {
    working.value = false
  }
}
async function removeHoliday(h) {
  if (working.value || !confirm(h.date + ' ' + h.name + ' 휴일을 삭제할까요?')) return
  working.value = true
  holidayError.value = ''
  try {
    await api.delete(props.base + 'holidays/' + h.id + '/')
    await loadHolidays()
  } catch (e) {
    holidayError.value = explain(e)
  } finally {
    working.value = false
  }
}
const skills = (row) =>
  Object.entries(row.skill_requirements || {}).map(([code, n]) => skillName(code) + ' ' + n + '명').join(', ')
</script>

<template>
  <div class="stack demand-calendar">
    <div class="row calendar-head">
      <button type="button" class="secondary" aria-label="이전 달" @click="move(-1)">‹</button>
      <h3>{{ monthLabel }}</h3>
      <button type="button" class="secondary" aria-label="다음 달" @click="move(1)">›</button>
      <span class="muted">수요 {{ monthDemandCount }}건 · 칸 안의 숫자는 최소/목표 인원</span>
    </div>
    <p v-if="holidayError" class="error" role="alert">{{ holidayError }}</p>
    <div class="calendar" role="grid" :aria-label="monthLabel + ' 인력 수요'">
      <div v-for="(name, i) in ['일', '월', '화', '수', '목', '금', '토']" :key="name" class="weekday"
        :class="{ sun: i === 0, sat: i === 6 }" role="columnheader">{{ name }}</div>
      <button
        v-for="date in cells"
        :key="date"
        type="button"
        class="day"
        role="gridcell"
        :class="{
          other: !date.startsWith(month),
          sun: weekday(date) === 0 || holidaysByDate[date],
          sat: weekday(date) === 6 && !holidaysByDate[date],
          today: date === today,
          picked: date === selected,
        }"
        :aria-pressed="date === selected"
        :aria-label="dayTitle(date) + (holidayName(date) ? ' ' + holidayName(date) : '') + ' 수요 ' + (byDate[date]?.length || 0) + '건'"
        @click="pick(date)"
      >
        <span class="date">{{ Number(date.slice(8)) }}</span>
        <span v-if="holidayName(date)" class="holiday-name">{{ holidayName(date) }}</span>
        <span v-for="d in byDate[date] || []" :key="d.id" class="need">
          <b>{{ shiftCode(d.shift_id) }}</b> {{ d.minimum_staff }}/{{ d.target_staff }}
        </span>
        <span v-if="byDate[date]?.length" class="need-count">{{ byDate[date].length }}</span>
      </button>
    </div>

    <section v-if="selected" ref="panel" class="card stack day-panel" aria-live="polite">
      <div class="row">
        <h3>{{ dayTitle(selected) }}</h3>
        <span v-for="h in holidaysByDate[selected] || []" :key="h.id" class="badge holiday-badge">
          {{ h.name }} · {{ h.national ? '법정 공휴일' : '사업장 휴일' }}
          <button v-if="!h.national && editable" type="button" class="danger mini" :disabled="working"
            :aria-label="h.name + ' 삭제'" @click="removeHoliday(h)">삭제</button>
        </span>
        <button v-if="editable" class="push" :disabled="busy" @click="emit('create', selected)">+ 이 날 수요 등록</button>
      </div>
      <p v-if="!byDate[selected]?.length" class="muted">이 날 등록된 인력 수요가 없습니다.</p>
      <div v-else class="scroll" tabindex="0" role="region" :aria-label="dayTitle(selected) + ' 인력 수요'">
        <table>
          <thead>
            <tr><th scope="col">교대</th><th scope="col">최소 인원</th><th scope="col">목표 인원</th><th scope="col">필수 자격</th><th v-if="editable" scope="col">관리</th></tr>
          </thead>
          <tbody>
            <tr v-for="d in byDate[selected]" :key="d.id">
              <th scope="row">{{ shiftCode(d.shift_id) }}</th>
              <td>{{ d.minimum_staff }}명</td>
              <td>{{ d.target_staff }}명</td>
              <td>{{ skills(d) || '—' }}</td>
              <td v-if="editable">
                <button class="secondary" :disabled="busy" @click="emit('edit', d)">수정</button>
                <button class="danger" :disabled="busy" @click="emit('remove', d)">삭제</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="holidaysByDate[selected]" class="muted">
        공휴일은 표시만 됩니다. 공휴일에 필요한 인원은 위 수요를 직접 수정하세요.
      </p>
    </section>
    <!-- 수요 등록·수정 폼(상위 화면이 이 자리로 옮겨 보여준다) -->
    <slot />
    <section v-if="selected && editable && !(holidaysByDate[selected] || []).some((h) => !h.national)" class="card stack">
      <h3>{{ dayTitle(selected) }} 사업장 휴일 지정</h3>
      <form class="row add-holiday" @submit.prevent="addHoliday">
        <label>휴일 이름<input v-model.trim="draft" required maxlength="100" placeholder="예: 창립기념일" /></label>
        <button class="secondary" :disabled="working">휴일 지정</button>
      </form>
    </section>
  </div>
</template>

<style scoped>
.calendar-head { align-items: center; gap: 8px; }
.calendar-head h3 { min-width: 7.5em; text-align: center; margin: 0; }
.calendar-head button { min-height: 36px; padding: 4px 14px; font-size: 18px; }
.calendar {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  border: 1px solid var(--line);
  border-radius: 14px;
  overflow: hidden;
}
.weekday {
  padding: 8px 0;
  text-align: center;
  font-size: 13px;
  font-weight: 700;
  color: var(--muted);
  background: var(--raised);
  border-bottom: 1px solid var(--line);
}
.day {
  all: unset;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-height: 104px;
  padding: 6px 7px;
  border-right: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  background: var(--panel);
  color: var(--text);
  cursor: pointer;
  font-size: 12px;
  position: relative;
}
.day:nth-child(7n) { border-right: none; }
.day:hover { background: var(--hover); }
.day:focus-visible { outline: 2px solid var(--focus); outline-offset: -2px; }
.day.other { opacity: 0.45; }
.day.picked { background: var(--blue-soft); box-shadow: inset 0 0 0 2px var(--primary); }
.date { font-weight: 700; font-size: 14px; }
.day.today .date {
  display: inline-grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--primary);
  color: #fff;
}
.sun, .sun .date { color: var(--red-ink); }
.sat, .sat .date { color: var(--blue); }
.holiday-name {
  color: var(--red-ink);
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.need { color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.need b { color: var(--blue-ink); }
.need-count { display: none; }
.holiday-badge { display: inline-flex; align-items: center; gap: 6px; background: var(--red-soft); color: var(--red-ink); }
.mini { min-height: 0; padding: 2px 8px; font-size: 12px; }
.add-holiday { align-items: end; }
td button + button { margin-left: 6px; }
@media (max-width: 600px) {
  .day { min-height: 64px; padding: 4px; }
  .need { display: none; }
  .need-count {
    display: inline-grid;
    place-items: center;
    align-self: flex-start;
    min-width: 20px;
    height: 20px;
    border-radius: 10px;
    background: var(--blue-soft);
    color: var(--blue-ink);
    font-weight: 700;
  }
  .holiday-name { font-size: 10px; }
}
</style>
