<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useWork } from '../work'
import { api } from '../api'
import Feedback from '../components/Feedback.vue'
import State from '../components/State.vue'
import ScheduleGrid from '../components/ScheduleGrid.vue'
const route = useRoute(),
  router = useRouter(),
  id = Number(route.params.id)
const { store, busy, error, note, run, rows, write, base } = useWork()
const schedules = ref([]),
  versions = ref([]),
  people = ref([]),
  shifts = ref([]),
  mine = ref([]),
  leaves = ref([])
const dates = ref({}),
  selected = ref(null),
  checks = ref({})
const schedule = computed(() => schedules.value.find((s) => s.id === id))
const v = computed(() => versions.value.find((item) => item.id === selected.value))
const history = ref([]),
  compare = ref(null),
  demands = ref([])
const staffing = computed(() => {
  if (!assignments.value.length || !schedule.value) return null
  const counts = new Map()
  for (const row of assignments.value) {
    if (row.leave_conflict) continue
    const key = row.work_date + '|' + row.shift_id
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  let target = 0,
    filled = 0,
    short = 0
  for (const row of demands.value) {
    if (row.work_date < schedule.value.start_date || row.work_date > schedule.value.end_date)
      continue
    const actual = counts.get(row.work_date + '|' + row.shift_id) || 0
    target += row.target_staff
    filled += Math.min(row.target_staff, actual)
    short += Math.max(row.minimum_staff - actual, 0)
  }
  return target ? { target, filled, short, rate: ((filled * 100) / target).toFixed(1) } : null
})
const differences = computed(() => {
  const other = versions.value.find((x) => x.id === compare.value)
  if (!other || !v.value || other.id === v.value.id) return []
  const index = (items) => new Map(items.map((a) => [a.employee_id + '|' + a.work_date, a.code]))
  const before = index(other.assignments),
    after = index(v.value.assignments)
  return [...new Set([...before.keys(), ...after.keys()])]
    .filter((k) => before.get(k) !== after.get(k))
    .map((k) => {
      const [eid, day] = k.split('|')
      const name = people.value.find((e) => e.id === Number(eid))?.name || '#' + eid
      return [day, name, before.get(k) || '휴무', after.get(k) || '휴무']
    })
    .sort((a, b) => a[0].localeCompare(b[0]))
})
const assignments = computed(() => (store.manager ? v.value?.assignments || [] : mine.value))
const range = computed(() => {
  if (store.manager) return [schedule.value.start_date, schedule.value.end_date]
  const days = mine.value.map((a) => a.work_date).sort()
  return [days[0], days.at(-1)]
})
const available = computed(() =>
  people.value.filter((e) => e.is_active || assignments.value.some((a) => a.employee_id === e.id)),
)
async function load() {
  if (!store.manager) {
    mine.value = await rows('my-schedule/')
    leaves.value = (await rows('leaves/')).filter((l) => l.status === 'approved')
  } else {
    schedules.value = await rows('schedules/')
    if (id) {
      if (!schedule.value) throw Error('근무표를 찾을 수 없습니다.')
      versions.value = await rows('schedules/' + id + '/versions/')
      selected.value =
        versions.value.find((item) => item.id === Number(route.query.version))?.id ??
        versions.value[0]?.id
    }
  }
  if (route.path === '/schedules') return
  people.value = await rows('employees/')
  shifts.value = await rows('shifts/')
  if (store.manager) {
    const active = people.value.filter((e) => e.is_active)
    const [summary, demandRows] = await Promise.all([
      api.get(base + 'planning-summary/'),
      rows('demands/'),
    ])
    demands.value = demandRows
    checks.value = {
      '활성 직원': active.length,
      '계약 등록 직원': summary.data.contracted,
      교대: shifts.value.length,
      '등록 수요': demands.value.length,
      '법령 조문': summary.data.law_articles,
      '승인 규칙': summary.data.approved_rules,
    }
  }
}
onMounted(() => run(load))
function create() {
  run(async () => {
    const s = await write('schedules/', dates.value)
    await router.push('/schedules/' + s.id)
  })
}
function removeDraft() {
  if (!confirm('아직 버전이 없는 이 기간을 삭제할까요?')) return
  run(async () => {
    await write('schedules/' + id + '/', {}, 'delete')
    await router.replace('/schedules')
  })
}
function calculate(publish) {
  if (publish && !confirm('이 버전을 확정할까요? 확정 후 변경에는 새 조율이 필요합니다.')) return
  run(
    async () => {
      const result = await write(
        'schedules/' +
          id +
          '/' +
          (publish ? 'versions/' + selected.value + '/confirm/' : 'generate/'),
        publish ? {} : { historical_assignments: history.value },
        'post',
        true,
      )
      await load()
      selected.value = result.id
    },
    publish ? '근무표를 확정했습니다.' : '계산 응답을 새 버전에 저장했습니다.',
  )
}
</script>
<template>
  <div class="stack">
    <Feedback :busy :error :note />
    <template v-if="route.path === '/schedules'">
      <div class="row">
        <p class="muted">기간을 선택하면 배정과 버전 이력을 확인할 수 있습니다.</p>
        <router-link to="/schedules/create" class="button push">+ 근무표 생성</router-link>
      </div>
      <p v-if="!schedules.length && !busy" class="card">등록한 근무표가 없습니다.</p>
      <router-link v-for="s in schedules" :key="s.id" :to="'/schedules/' + s.id" class="card row">
        <strong>{{ s.start_date }} ~ {{ s.end_date }}</strong
        ><State :value="s.status" /><span class="push">상세 보기 →</span>
      </router-link>
    </template>
    <template v-else-if="store.manager">
      <details class="card" :open="!id">
        <summary>계산 전 점검 · 사업장 전체</summary>
        <div class="row">
          <span class="badge" v-for="(n, k) in checks" :key="k">{{ k }} {{ n }}</span>
        </div>
        <p class="muted">
          선택 기간의 계약 및 수요 등록 여부를 확인하세요. 미검증 법령과 실험용 규칙은 운영 확정에
          사용할 수 없습니다.
        </p>
      </details>
      <form class="card stack" v-if="!id" @submit.prevent="create">
        <h2>근무 기간 등록</h2>
        <p>기존 근무표와 겹치지 않게 기간을 등록한 뒤 상세 화면에서 계산을 요청하세요.</p>
        <div class="row">
          <label>시작일<input type="date" required v-model="dates.start_date" /></label>
          <label
            >종료일<input type="date" required v-model="dates.end_date" :min="dates.start_date"
          /></label>
          <button :disabled="busy">등록하고 상세 보기</button>
        </div>
      </form>
      <article class="card stack" v-if="schedule">
        <div class="row">
          <h2>{{ schedule.start_date }} ~ {{ schedule.end_date }}</h2>
          <State :value="schedule.status" />
          <button
            v-if="!busy && !error && !versions.length && schedule.status === 'draft'"
            class="danger"
            @click="removeDraft"
          >
            초안 삭제
          </button>
          <button
            v-if="!versions.some((item) => item.status === 'confirmed')"
            class="push"
            :disabled="busy"
            @click="calculate(false)"
          >
            {{ store.user.mock ? '모의 계산 요청' : '새 버전 계산' }}
          </button>
        </div>
        <details v-if="!versions.some((item) => item.status === 'confirmed')">
          <summary>시작 전 7일 근무 이력 입력 · {{ history.length }}건</summary>
          <p class="muted">
            등록 교대와 일치하는 근무만 입력하세요. 다른 확정표와 겹치는 이력은 중복 등록할 수
            없습니다. 이 화면에서 계산하는 버전에만 적용됩니다.
          </p>
          <div class="row" v-for="(h, i) in history" :key="i">
            <select aria-label="이력 직원" v-model="h.employee_id">
              <option v-for="e in people.filter((x) => x.is_active)" :key="e.id" :value="e.id">
                {{ e.name }}
              </option>
            </select>
            <input aria-label="이력 근무일" type="date" v-model="h.work_date" />
            <select aria-label="이력 교대" v-model="h.shift_id">
              <option v-for="s in shifts" :key="s.id" :value="s.id">{{ s.code }}</option>
            </select>
            <button class="secondary" @click="history.splice(i, 1)">제외</button>
          </div>
          <button
            class="secondary"
            :disabled="busy || !people.length || !shifts.length"
            @click="
              history.push({
                employee_id: people.find((e) => e.is_active)?.id,
                shift_id: shifts[0].id,
                work_date: '',
              })
            "
          >
            이력 추가
          </button>
        </details>
        <div class="row" v-if="v">
          <select v-model="selected" aria-label="근무표 버전">
            <option v-for="item in versions" :key="item.id" :value="item.id">
              v{{ item.version_number }} (#{{ item.id }}) · {{ item.solver_status }}
            </option>
          </select>
          <State :value="v.status" />
          <span class="badge">{{
            v.solver_status === 'NOT_RUN'
              ? '합성 기준표 · 계산 미실행'
              : v.mock
                ? '모의 결과 · 확정 불가'
                : v.demo_only
                  ? '실험 결과'
                  : '운영 결과'
          }}</span>
          <button v-if="v.finalizable" :disabled="busy" @click="calculate(true)">
            {{ v.demo_only ? '실험용 확정' : '확정' }}
          </button>
          <router-link
            class="button push"
            v-if="
              !busy &&
              v.status !== 'invalidated' &&
              (v.status === 'confirmed' ||
                v.solver_status === 'INFEASIBLE' ||
                (store.user.mock && v.solver_status === 'NOT_RUN'))
            "
            :to="{
              path: '/adjustments',
              query: {
                version: v.id,
                event:
                  v.status === 'confirmed'
                    ? 'repair'
                    : v.solver_status === 'NOT_RUN'
                      ? 'absence'
                      : 'initial',
              },
            }"
            >조건 조율 요청</router-link
          >
        </div>
        <p v-else-if="!busy" class="muted">계산된 버전이 없습니다.</p>
        <template v-if="v">
          <p v-if="v.solver_status === 'UNKNOWN'" class="warn">
            제한 시간 내 판정하지 못했습니다. 조건을 확인하고 다시 계산하세요.
          </p>
          <p v-if="v.solver_status === 'INFEASIBLE'" class="warn">
            현재 조건을 모두 만족하는 배정이 없습니다. 충돌 근거를 확인하고 선택 조건을 조율하세요.
          </p>
          <div v-if="v.metrics.conflicts?.length">
            <strong>조건 충돌</strong>
            <pre>{{ v.metrics.conflicts }}</pre>
          </div>
          <p v-if="staffing" class="muted">
            교대별 목표 충족률 {{ staffing.rate }}% ({{ staffing.filled }} / {{ staffing.target }})
            · 최소 인원 부족 합계 {{ staffing.short }}명 · 현재 수요 기준, 승인 휴가 충돌 제외
          </p>
          <p v-else-if="v.metrics.coverage_percent != null">
            목표 인력 충족률 {{ v.metrics.coverage_percent }}% · 목표 미달 {{ v.metrics.D }}명
          </p>
          <details
            v-if="
              v.assignments.length &&
              versions.some((x) => x.id !== selected && x.assignments.length)
            "
          >
            <summary>이전 배정과 비교</summary>
            <select aria-label="비교 버전" v-model="compare">
              <option :value="null">기준 버전 선택</option>
              <option
                v-for="b in versions.filter((x) => x.id !== selected && x.assignments.length)"
                :value="b.id"
                :key="b.id"
              >
                v{{ b.version_number }} · {{ b.solver_status }}
              </option>
            </select>
            <p v-if="compare && compare !== selected">
              기준 → 현재 · 변경 {{ differences.length }}건
            </p>
            <p v-for="row in differences" :key="row.join('|')">
              {{ row[0] }} · {{ row[1] }} · {{ row[2] }} → {{ row[3] }}
            </p>
          </details>
          <details>
            <summary>검증 지표</summary>
            <pre>{{ v.metrics }}</pre>
          </details>
        </template>
      </article>
    </template>
    <template v-else>
      <p v-if="!mine.length && !busy" class="card">
        확정된 배정이 없습니다. 합성 기준표와 모의 계산 결과는 개인 근무표에 표시되지 않습니다.
      </p>
      <p v-if="mine.some((a) => a.demo_only)" class="warn">실험용 배정이 포함되어 있습니다.</p>
      <p v-for="l in leaves" :key="l.id" class="card">
        승인 휴가 · {{ l.start_at.slice(0, 16).replace('T', ' ') }} ~
        {{ l.end_at.slice(0, 16).replace('T', ' ') }}
      </p>
    </template>
    <p v-if="assignments.some((a) => a.needs_repair || a.leave_conflict)" class="warn">
      승인 휴가와 배정을 다시 조율해야 합니다. 충돌 표시가 있는 교대는 정상 근무로 안내되지
      않습니다.
    </p>
    <ScheduleGrid
      v-if="assignments.length && people.length"
      :key="selected"
      :assignments
      :people="available"
      :shifts
      :start="range[0]"
      :end="range[1]"
    />
  </div>
</template>
