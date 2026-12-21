<script setup>
import { ref, onMounted, computed } from 'vue'
import { Bar } from 'vue-chartjs'
import { Chart, CategoryScale, LinearScale, BarElement, Tooltip } from 'chart.js'
import { useWork } from '../work'
import { api } from '../api'
import Feedback from '../components/Feedback.vue'
import State from '../components/State.vue'
import Icon from '../components/Icon.vue'
Chart.register(CategoryScale, LinearScale, BarElement, Tooltip)
const { store, rows, run, busy, error, base } = useWork()
const plans = ref([]),
  leaves = ref([]),
  actions = ref([]),
  shifts = ref([]),
  inventory = ref(null),
  grants = ref([])
const manager = store.manager
const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date())
const showStatistics = ref(false)
const schedulesPath = manager ? '/schedules' : '/my-schedule'
const leavesPath = manager ? '/leaves' : '/my-leaves'
onMounted(() =>
  run(async () => {
    const [schedule, leave, action, shift, details] = await Promise.all([
      rows(manager ? 'schedules/' : 'my-schedule/'),
      rows('leaves/'),
      rows(manager ? 'adjustments/?summary=1' : 'my-consents/'),
      rows('shifts/'),
      manager ? api.get(base + 'data/').then(({ data }) => data) : rows('leave-grants/'),
    ])
    plans.value = schedule
    leaves.value = leave
    actions.value = action
    shifts.value = shift
    if (manager) inventory.value = details
    else grants.value = details
  }),
)
const pending = computed(() => leaves.value.filter((l) => l.status === 'pending'))
const setup = computed(() => {
  const data = inventory.value
  if (!data) return []
  return [
    ['활성 직원 등록', '/employees', data.active_employees],
    ['교대 유형 등록', '/settings/shifts', data.shifts],
    ['현재 근로계약 확인', '/employees', data.active_employees && !data.missing_current_contract],
    ['인력 수요 등록', '/settings/demands', data.demands],
    ['첫 근무표 기간 등록', '/schedules/create', data.schedules],
  ]
})
const todayShifts = computed(() => plans.value.filter((p) => p.work_date === today))
const nextShift = computed(() => [...plans.value]
  .filter((p) => p.work_date > today && !p.leave_conflict)
  .sort((a, b) => a.work_date.localeCompare(b.work_date))[0])
const balance = computed(() => grants.value
  .filter((g) => g.granted_date <= today && g.expiry_date >= today)
  .reduce((sum, g) => sum + g.balance_minutes, 0))
const recent = computed(() =>
  [...plans.value]
    .sort((a, b) => (manager ? b.id - a.id : b.work_date.localeCompare(a.work_date)))
    .slice(0, 2),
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
].filter(([, , count]) => count > 0))
const totals = computed(() => {
  if (manager) return shifts.value.map((s) => inventory.value?.target_by_shift[s.id] || 0)
  const byShift = new Map()
  for (const row of plans.value) {
    if (row.leave_conflict) continue
    byShift.set(row.shift_id, (byShift.get(row.shift_id) || 0) + 1)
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
      </div>
      <router-link class="button push" :to="manager ? '/schedules/create' : leavesPath"
        ><Icon :name="manager ? 'plus' : 'leave'" :size="17" />{{
          manager ? '근무표 생성' : '휴가 신청'
        }}</router-link
      >
    </section>
    <template v-if="!busy && !error">
      <section v-if="manager && inventory && (Object.keys(inventory.assigned_today_by_shift).length || Object.keys(inventory.demo_assigned_today_by_shift).length)" class="card stack">
        <div class="row">
          <h2>오늘의 확정표 배정</h2>
          <router-link class="push" to="/data-management">사업장 데이터 · 활성 직원 {{ inventory.active_employees }}명</router-link>
        </div>
        <div class="row" v-if="Object.keys(inventory.assigned_today_by_shift).length">
          <span v-for="(count, code) in inventory.assigned_today_by_shift" :key="code">{{ code }} · {{ count }}명</span>
        </div>
        <p v-else class="muted">오늘 확정표에 배정된 근무가 없습니다.</p>
        <div class="row" v-if="Object.keys(inventory.demo_assigned_today_by_shift).length">
          <State value="demo_only" />
          <span v-for="(count, code) in inventory.demo_assigned_today_by_shift" :key="code">{{ code }} · {{ count }}명</span>
        </div>
      </section>
      <section v-if="manager && setup.some(([, , done]) => !done)" class="card stack">
        <h2>초기 설정</h2>
        <div class="row">
          <router-link v-for="[label, path, done] in setup" :key="label" :to="path">
            {{ label }} · {{ done ? '완료' : '필요' }}
          </router-link>
        </div>
      </section>
      <div v-if="!manager" class="grid">
        <section class="card stack">
          <h2>오늘의 근무</h2>
          <p v-if="!todayShifts.length" class="muted">오늘 확정된 배정이 없습니다.</p>
          <div v-for="shift in todayShifts" :key="shift.version_id" class="row">
            {{ shift.leave_conflict ? '승인 휴가 · 재조율 필요' : shift.code + ' · ' + shift.minutes + '분' }}
            <State v-if="shift.demo_only" value="demo_only" />
          </div>
          <router-link :to="schedulesPath">개인 근무표</router-link>
        </section>
        <section class="card stack">
          <h2>다음 근무와 휴가</h2>
          <div v-if="nextShift" class="row">
            {{ nextShift.work_date }} · {{ nextShift.code }}
            <State v-if="nextShift.demo_only" value="demo_only" />
          </div>
          <p v-else class="muted">예정된 확정 배정이 없습니다.</p>
          <router-link :to="leavesPath">오늘 유효한 연차 잔여량 {{ balance }}분</router-link>
        </section>
      </div>
      <div v-if="tiles.length" class="tiles">
        <router-link class="card" v-for="[icon, name, count, path] in tiles" :key="path" :to="path">
          <div class="row">
            <span class="symbol" :class="icon"><Icon :name="icon" :size="21" /></span> {{ name
            }}<Icon name="next" class="push" :size="16" />
          </div>
          <strong>{{ count }}</strong>건
        </router-link>
      </div>
      <div class="grid overview">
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
              v-for="l in (manager ? pending : leaves).slice(0, 2)"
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
      <details class="card overview" @toggle="showStatistics = $event.currentTarget.open">
        <summary>근무 통계</summary>
        <div v-if="showStatistics" class="stack">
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
        </div>
      </details>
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
  padding: 17px 22px;
}
.welcome h2 {
  font-size: 24px;
}
.welcome .button {
  background: white;
  color: #185bdd;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(180px, 100%), 1fr));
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
}
@media (max-width: 640px) {
  .welcome {
    padding: 17px;
    gap: 8px;
  }
  .welcome h2 {
    font-size: 18px;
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
