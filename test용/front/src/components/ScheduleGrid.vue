<script setup>
import { computed } from 'vue'

// instance: 입력 스냅샷(to_dict 형식), result: 공통 결과 JSON
// selectable=true면 칸 클릭 시 'cell' 이벤트 (결근/연차 선택용)
const props = defineProps({
  instance: { type: Object, required: true },
  result: { type: Object, default: null },
  selected: { type: Array, default: () => [] },
  selectable: { type: Boolean, default: false },
})
const emit = defineEmits(['cell'])

const key = (e, d) => `${e}|${d}`
const assign = computed(() => {
  const m = {}
  for (const a of props.result?.assignments || []) m[key(a.employee, a.date)] = a.shift
  return m
})
const baseline = computed(() => {
  if (!props.instance.baseline) return null
  const m = {}
  for (const b of props.instance.baseline) m[key(b.employee, b.date)] = b.shift
  return m
})
const setOf = (list, f) => new Set((list || []).map(f))
const unavailable = computed(() => setOf(props.instance.unavailable, (r) => key(r.employee, r.date)))
const fixed = computed(() => setOf(props.instance.fixed, (r) => key(r.employee, r.date)))
const wantOff = computed(() => setOf(props.instance.want_off, (r) => key(r.employee, r.date)))
const wantShift = computed(() => {
  const m = {}
  for (const r of props.instance.want_shift || []) m[key(r.employee, r.date)] = r.shift
  return m
})
const selectedSet = computed(() => setOf(props.selected, (r) => key(r.employee, r.date)))
const shiftIds = computed(() => props.instance.shifts.map((s) => s.id))
const staffing = computed(() => {
  const m = {}
  for (const s of props.instance.staffing || []) m[key(s.date, s.shift)] = s
  return m
})

function workMinutes(s) {
  const t = (x) => (x ? +x.slice(0, 2) * 60 + +x.slice(3) : 0)
  return t(s.end) - t(s.start) - (s.break_start ? t(s.break_end) - t(s.break_start) : 0)
}
const minutesOf = computed(() => Object.fromEntries(props.instance.shifts.map((s) => [s.id, workMinutes(s)])))

function total(e) {
  return props.instance.dates.reduce((acc, d) => acc + (minutesOf.value[assign.value[key(e, d)]] || 0), 0)
}
function count(d, s) {
  return props.instance.employees.filter((e) => assign.value[key(e.id, d)] === s).length
}
function changed(e, d) {
  if (!baseline.value || !props.result?.assignments) return false
  return (baseline.value[key(e, d)] ?? null) !== (assign.value[key(e, d)] ?? null)
}
const dayLabel = (d) => {
  const dt = new Date(d + 'T00:00:00')
  return `${dt.getMonth() + 1}/${dt.getDate()} (${'일월화수목금토'[dt.getDay()]})`
}
</script>

<template>
  <div class="wrap">
    <table class="sched">
      <thead>
        <tr>
          <th>직원</th>
          <th v-for="d in instance.dates" :key="d">{{ dayLabel(d) }}</th>
          <th>합계</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="e in instance.employees" :key="e.id">
          <td class="emp">
            <b>{{ e.id }}</b>
            <span v-for="q in e.qualifications" :key="q" class="qual">{{ q }}</span>
            <div class="small muted">상한 {{ Math.min(2400, e.weekly_cap_minutes) / 60 }}h · B {{ e.contract_weekly_minutes / 60 }}h</div>
          </td>
          <td
            v-for="d in instance.dates"
            :key="d"
            class="cell"
            :class="{
              unavail: unavailable.has(key(e.id, d)),
              changed: changed(e.id, d),
              selected: selectedSet.has(key(e.id, d)),
              clickable: selectable,
            }"
            @click="selectable && emit('cell', { employee: e.id, date: d })"
          >
            <span v-if="assign[key(e.id, d)]" class="shift" :class="'s-' + assign[key(e.id, d)]">
              {{ assign[key(e.id, d)] }}
            </span>
            <span v-else-if="unavailable.has(key(e.id, d))" class="muted">불가</span>
            <span v-else class="muted">·</span>
            <span class="marks">
              <span v-if="fixed.has(key(e.id, d))" title="고정 배정">🔒</span>
              <span v-if="wantOff.has(key(e.id, d))" title="희망 휴무">☾</span>
              <span v-if="wantShift[key(e.id, d)]" :title="'희망 근무 ' + wantShift[key(e.id, d)]">♥{{ wantShift[key(e.id, d)] }}</span>
            </span>
            <div v-if="changed(e.id, d)" class="small was">기준: {{ baseline[key(e.id, d)] || '휴무' }}</div>
          </td>
          <td>{{ (total(e.id) / 60).toFixed(1) }}h</td>
        </tr>
      </tbody>
      <tfoot v-if="result?.assignments">
        <tr v-for="s in shiftIds" :key="s">
          <td class="small"><span class="shift" :class="'s-' + s">{{ s }}</span> 인원</td>
          <td v-for="d in instance.dates" :key="d" class="small">
            <span
              :class="{
                error: count(d, s) < (staffing[key(d, s)]?.min || 0),
                warn: count(d, s) < (staffing[key(d, s)]?.target || 0),
              }"
            >{{ count(d, s) }}</span>
            <span class="muted"> / {{ staffing[key(d, s)]?.min ?? 0 }}–{{ staffing[key(d, s)]?.target ?? 0 }}</span>
          </td>
          <td></td>
        </tr>
      </tfoot>
    </table>
    <p class="small muted">
      🔒 고정 · ☾ 희망 휴무 · ♥ 희망 근무 · 하단 n / 최소–목표 · 노란 테두리 = 기준 근무표 대비 변경
    </p>
  </div>
</template>

<style scoped>
.wrap { overflow-x: auto; }
.sched th, .sched td { text-align: center; white-space: nowrap; }
.sched td.emp { text-align: left; }
.cell { min-width: 74px; position: relative; }
.cell.unavail { background: repeating-linear-gradient(45deg, #f4f4f5, #f4f4f5 6px, #ebebee 6px, #ebebee 12px); }
.cell.changed { outline: 2px solid #f0b429; outline-offset: -2px; }

.cell.clickable { cursor: pointer; }
.cell.clickable:hover { background: #eef2ff; }
.cell.selected, .cell.selected:hover { background: #fde2e2; box-shadow: inset 0 0 0 2px #e05252; }
.shift { display: inline-block; min-width: 26px; padding: 0 .4rem; border-radius: 4px; font-weight: 700; background: #eee; }
.s-D { background: var(--shift-D); }
.s-E { background: var(--shift-E); }
.s-M { background: var(--shift-M); }
.marks { margin-left: .2rem; font-size: 11px; color: var(--muted); }
.qual { margin-left: .3rem; font-size: 11px; background: #ede9fe; color: #5b21b6; padding: 0 .3rem; border-radius: 4px; }
.was { color: var(--warn); }
</style>
