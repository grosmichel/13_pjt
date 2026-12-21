<script setup>
import { ref, onMounted, computed } from 'vue'
import { Bar } from 'vue-chartjs'
import { Chart, CategoryScale, LinearScale, BarElement, Tooltip } from 'chart.js'
import { useWork } from '../work'
import Feedback from '../components/Feedback.vue'
import State from '../components/State.vue'
import Icon from '../components/Icon.vue'
import WeekPattern from '../components/WeekPattern.vue'
Chart.register(CategoryScale, LinearScale, BarElement, Tooltip)
const { store, rows, run, busy, error } = useWork()
const plans = ref([]),
  leaves = ref([]),
  actions = ref([]),
  shifts = ref([]),
  demands = ref([])
const manager = store.manager
const systemName = String(store.workplace.work_system).replace(/^(\d+)_shift$/, '$1교대')
const schedulesPath = manager ? '/schedules' : '/my-schedule'
const leavesPath = manager ? '/leaves' : '/my-leaves'
onMounted(() =>
  run(async () => {
    const [schedule, leave, action, shift, demand] = await Promise.all([
      rows(manager ? 'schedules/' : 'my-schedule/'),
      rows('leaves/'),
      rows(manager ? 'adjustments/?summary=1' : 'my-consents/'),
      rows('shifts/'),
      manager ? rows('demands/') : [],
    ])
    plans.value = schedule
    leaves.value = leave
    actions.value = action
    shifts.value = shift
    demands.value = demand
  }),
)
const pending = computed(() => leaves.value.filter((l) => l.status === 'pending'))
const recent = computed(() =>
  [...plans.value]
    .sort((a, b) => (manager ? b.id - a.id : b.work_date.localeCompare(a.work_date)))
    .slice(0, 4),
)
const tiles = computed(() => [
  [
    'calendar',
    manager ? '재조율 필요' : '근무 충돌',
    plans.value.filter((p) => (manager ? p.status === 'needs_repair' : p.leave_conflict)).length,
    schedulesPath,
  ],
  ['leave', '휴가 승인 대기', pending.value.length, leavesPath + '?status=pending'],
  [
    'adjust',
    manager ? '진행 중인 조율' : '동의 대기',
    actions.value.filter((a) => ['pending', 'proposed', 'selected'].includes(a.status)).length,
    manager ? '/adjustments' : '/my-consents',
  ],
])
const totals = computed(() => {
  const byShift = new Map()
  for (const row of manager ? demands.value : plans.value) {
    if (!manager && row.leave_conflict) continue
    byShift.set(row.shift_id, (byShift.get(row.shift_id) || 0) + (row.target_staff ?? 1))
  }
  return shifts.value.map((s) => byShift.get(s.id) || 0)
})
const chart = computed(() => ({
  labels: shifts.value.map((s) => s.code),
  datasets: [
    {
      label: manager ? '목표 인원 합계' : '배정 횟수',
      backgroundColor: '#3974e9',
      hoverBackgroundColor: '#1853cf',
      borderRadius: 6,
      maxBarThickness: 52,
      data: totals.value,
    },
  ],
}))
const options = {
  animation: false,
  maintainAspectRatio: false,
  scales: {
    x: { grid: { display: false }, border: { display: false } },
    y: {
      beginAtZero: true,
      grid: { color: '#e8eef6' },
      border: { display: false },
      ticks: { precision: 0, maxTicksLimit: 6 },
    },
  },
}
</script>
<template>
  <div class="stack">
    <Feedback :busy :error />
    <section class="welcome row">
      <div>
        <h2>{{ manager ? '사업장 근무 현황' : '나의 근무 현황' }}</h2>
        <p>
          {{ store.workplace.name
          }}<span v-if="!store.workplace.name.includes(systemName)"> · {{ systemName }}</span>
        </p>
      </div>
      <WeekPattern class="pattern" />
      <router-link class="button push" :to="manager ? '/schedules/create' : leavesPath"
        ><Icon :name="manager ? 'plus' : 'leave'" :size="17" />{{
          manager ? '근무표 생성' : '휴가 신청'
        }}</router-link
      >
    </section>
    <template v-if="!busy && !error">
      <div class="tiles">
        <router-link class="card" v-for="[icon, name, count, path] in tiles" :key="path" :to="path">
          <div class="row">
            <span class="symbol" :class="icon"><Icon :name="icon" :size="21" /></span> {{ name
            }}<Icon name="next" class="push" :size="16" />
          </div>
          <strong>{{ count }}</strong>건
        </router-link>
      </div>
      <div class="grid overview">
        <div class="stack">
          <section class="card">
            <div class="row">
              <h2>{{ manager ? '최근 근무표' : '최근 배정' }}</h2>
              <router-link class="push" :to="schedulesPath"
                >전체 보기 <Icon name="next" :size="14"
              /></router-link>
            </div>
            <p v-if="!recent.length" class="muted">
              {{
                manager
                  ? '직원과 계약, 교대, 인력 수요를 등록한 뒤 근무표를 생성하세요.'
                  : '확정된 근무가 없습니다.'
              }}
            </p>
            <div v-for="p in recent" :key="p.id || p.work_date" class="row line">
              <template v-if="manager">
                <router-link :to="'/schedules/' + p.id"
                  >{{ p.start_date }} ~ {{ p.end_date }}</router-link
                >
                <State class="push" :value="p.status" />
              </template>
              <template v-else>
                {{ p.work_date }} · {{ p.leave_conflict ? '승인 휴가 · 재조율 필요' : p.code }}
                <State v-if="p.demo_only" class="push" value="demo_only" />
              </template>
            </div>
          </section>
          <section class="card">
            <div class="row">
              <h2>{{ manager ? '검토할 휴가' : '내 휴가 신청' }}</h2>
              <router-link class="push" :to="leavesPath"
                >전체 보기 <Icon name="next" :size="14"
              /></router-link>
            </div>
            <p v-if="!(manager ? pending : leaves).length" class="muted">
              {{ manager ? '검토할 신청이 없습니다.' : '아직 신청한 휴가가 없습니다.' }}
            </p>
            <router-link
              v-for="l in (manager ? pending : leaves).slice(0, 3)"
              :key="l.id"
              class="row line"
              :to="{ path: leavesPath, query: { request: l.id } }"
            >
              <div>
                <b>{{ manager ? l.employee_name : '연차' }} · {{ l.requested_minutes }}분</b>
                <p class="muted">
                  {{ l.start_at.slice(0, 10) }} · {{ l.estimated ? '사전 신청' : '예정표 기준' }}
                </p>
              </div>
              <State class="push" :value="l.status" />
            </router-link>
          </section>
        </div>
        <section class="card stack">
          <div>
            <h2>{{ manager ? '교대별 목표 인원 합계' : '교대별 배정 횟수' }}</h2>
            <p class="muted">전체 등록 기간 기준{{ manager ? '' : ' · 승인 휴가 충돌 제외' }}</p>
          </div>
          <template v-if="totals.some((total) => total > 0)">
            <div class="plot"><Bar :data="chart" :options="options" aria-hidden="true" /></div>
            <div class="row totals">
              <span v-for="(s, i) in shifts" :key="s.id"
                >{{ s.code }}
                <b>{{ totals[i].toLocaleString() }}{{ manager ? '명' : '회' }}</b></span
              >
            </div>
          </template>
          <p v-else-if="!shifts.length" class="muted">등록한 교대가 없습니다.</p>
          <p v-else class="muted">
            {{ manager ? '등록된 목표 인원이 없습니다.' : '집계할 근무 배정이 없습니다.' }}
          </p>
        </section>
      </div>
    </template>
  </div>
</template>
<style scoped>
.welcome {
  position: relative;
  overflow: hidden;
  isolation: isolate;
  background: linear-gradient(108deg, #112c55, #1a4c98);
  color: white;
  border-radius: 16px;
  padding: 27px 30px;
}
.welcome h2 {
  font-size: 24px;
}
.welcome p {
  color: #c9dfff;
  font-size: 14px;
  margin-top: 4px;
}
.welcome .button {
  background: white;
  color: #185bdd;
}
.pattern {
  position: absolute;
  z-index: -1;
  transform: rotate(-10deg);
  opacity: 0.32;
  right: 23%;
  width: 260px;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.tiles .card {
  padding: 18px 22px;
  font-size: 14px;
}
.tiles .row {
  color: #435977;
  font-size: 15px;
}
.symbol {
  border-radius: 11px;
  width: 36px;
  height: 36px;
  display: grid;
  place-items: center;
  background: #e7efff;
  color: #185cde;
}
.leave {
  color: #0a8375;
  background: #ddf7f1;
}
.adjust {
  color: #7051c6;
  background: #f1ebff;
}
.tiles strong {
  display: inline-block;
  font-size: 30px;
  margin: 5px 6px 0 0;
  font-variant-numeric: tabular-nums;
}
.overview {
  font-size: 14px;
}
.overview > .stack > section {
  flex: 1;
}
.overview .card > .muted,
.line {
  padding-top: 15px;
  margin-top: 15px;
  border-top: 1px solid var(--line);
}
.line {
  color: var(--navy);
}
.plot {
  position: relative;
  min-height: 170px;
  flex: 1;
}
.totals {
  font-size: 13px;
  justify-content: space-evenly;
  color: #536580;
}
.totals b {
  color: #173763;
  margin-left: 4px;
}
@media (max-width: 1000px) {
  .tiles .card {
    padding: 14px;
  }
  .tiles .row {
    gap: 6px;
    font-size: 14px;
  }
  .pattern {
    right: 26%;
    width: 188px;
  }
}
@media (max-width: 640px) {
  .welcome {
    padding: 17px;
    gap: 8px;
  }
  .welcome h2 {
    font-size: 18px;
  }
  .welcome p {
    display: none;
  }
  .pattern {
    opacity: 0.12;
  }
  .welcome .button {
    font-size: 13px;
    padding: 8px 10px;
    min-height: 38px;
  }
  .tiles {
    gap: 7px;
  }
  .tiles .card {
    padding: 11px 7px;
    font-size: 12px;
  }
  .tiles .row {
    gap: 7px;
    font-size: 12px;
    justify-content: center;
  }
  .tiles .push {
    display: none;
  }
  .symbol {
    display: none;
  }
  .tiles strong {
    font-size: 22px;
    margin-top: 3px;
  }
  .tiles .card {
    text-align: center;
  }
  .line {
    font-size: 13px;
  }
}
</style>
