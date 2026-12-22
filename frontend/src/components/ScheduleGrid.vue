<script setup>
import { computed, ref } from 'vue'
const props = defineProps({
  assignments: Array,
  people: Array,
  shifts: Array,
  start: String,
  end: String,
})
const focus = ref(props.start),
  mode = ref('week'),
  person = ref(null)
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
const days = computed(() => {
  const day = focus.value || props.start
  const week = mode.value === 'week'
  const first = week
    ? shiftDate(day, -((new Date(day).getUTCDay() + 6) % 7))
    : day.slice(0, 7) + '-01'
  const count = week
    ? 7
    : new Date(Date.UTC(Number(day.slice(0, 4)), Number(day.slice(5, 7)), 0)).getUTCDate()
  return Array.from({ length: count }, (_, n) => shiftDate(first, n))
})
const table = computed(() => {
  const cells = new Map(props.assignments.map((a) => [a.employee_id + '-' + a.work_date, a]))
  return props.people
    .filter((p) => !person.value || person.value === p.id)
    .map((p) => {
      const shifts = days.value.map((d) => cells.get(p.id + '-' + d))
      return {
        id: p.id,
        name: p.name,
        shifts,
        total: shifts.reduce((t, a) => t + (a && !a.leave_conflict ? a.minutes : 0), 0),
      }
    })
})
const within = (day) => day >= props.start && day <= props.end
const dayName = (date) => '일월화수목금토'[new Date(date).getUTCDay()]
const palette = ['#dcecff', '#d7f5ef', '#fff0ce', '#f2e4ff', '#fcdfe4', '#d4f4fd']
const color = (id) => palette[(id - 1) % palette.length]
</script>
<template>
  <article class="card stack">
    <div class="row">
      <h2>근무 배정</h2>
      <select v-if="people.length > 1" v-model="person" aria-label="직원 보기">
        <option :value="null">전체 직원</option>
        <option v-for="p in people" :key="p.id" :value="p.id">{{ p.name }}</option>
      </select>
      <div class="segments push">
        <button :aria-pressed="mode === 'week'" :class="{ secondary: mode !== 'week' }" @click="mode = 'week'">주간</button>
        <button :aria-pressed="mode === 'month'" :class="{ secondary: mode !== 'month' }" @click="mode = 'month'">월간</button>
      </div>
    </div>
    <div class="row">
      <button class="secondary" :disabled="days[0] <= start || !focus" @click="move(-1)">
        이전
      </button>
      <input aria-label="기준일" type="date" :value="focus" :min="start" :max="end" @change="changeFocus" />
      <button class="secondary" :disabled="days.at(-1) >= end || !focus" @click="move(1)">
        다음
      </button>
      <span class="muted">조회 범위 {{ start }} ~ {{ end }}</span>
    </div>
    <div class="scroll" tabindex="0" role="region" aria-label="직원별 근무 배정표">
      <table>
        <thead>
          <tr>
            <th scope="col">직원</th>
            <th v-for="d in days" :key="d" scope="col">{{ d.slice(5) }} {{ dayName(d) }}</th>
            <th scope="col">근로분</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in table" :key="p.id">
            <th scope="row">{{ p.name }}</th>
            <td v-for="(a, i) in p.shifts" :key="days[i]">
              <span v-if="a?.leave_conflict" class="warn">휴가 충돌</span>
              <span v-else-if="a" class="chip" :style="{ background: color(a.shift_id) }">{{
                a.code
              }}</span>
              <small v-else>{{ within(days[i]) ? '—' : '' }}</small>
            </td>
            <td>
              <strong>{{ p.total }}</strong>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="row">
      <span v-for="s in shifts" :key="s.id" class="chip" :style="{ background: color(s.id) }"
        >{{ s.code }} · {{ s.start_time.slice(0, 5) }}~{{ s.cross_midnight ? '익일 ' : ''
        }}{{ s.end_time.slice(0, 5) }} · {{ s.working_minutes }}분</span
      >
    </div>
    <p class="muted">
      — 배정 없음 · 합계는 표시 기간에 시작한 교대 기준이며 승인 휴가와 충돌한 교대는 제외합니다.
    </p>
  </article>
</template>
<style scoped>
th:first-child {
  position: sticky;
  left: 0;
  z-index: 1;
}
thead th:first-child {
  z-index: 2;
}
tbody th {
  background: #f8fafe;
}
thead th:not(:first-child) {
  text-align: center;
}
td {
  text-align: center;
}
.chip,
.warn {
  border-radius: 6px;
  padding: 6px 10px;
  display: inline-block;
  font-size: 13px;
  font-weight: 600;
}
</style>
