<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useWork } from '../work'
import { api, explain } from '../api'
import Feedback from '../components/Feedback.vue'
import State from '../components/State.vue'
import ScheduleGrid from '../components/ScheduleGrid.vue'
import EmployeeAvailability from '../components/EmployeeAvailability.vue'
import PersonalCalendar from '../components/PersonalCalendar.vue'
import WorkplaceUpdates from '../components/WorkplaceUpdates.vue'
import { formatDuration } from '../duration'
import { holidayMap } from '../holidays'
const route = useRoute(),
  router = useRouter(),
  id = Number(route.params.id)
const { store, busy, error, note, run, rows, write, base } = useWork()
const schedules = ref([]),
  versions = ref([]),
  people = ref([]),
  shifts = ref([])
const dates = ref({}),
  selected = ref(null),
  checks = ref({})
const schedule = computed(() => schedules.value.find((s) => s.id === id))
const v = computed(() => versions.value.find((item) => item.id === selected.value))
const solution = computed(() => v.value?.metrics.suggestion)
const engineReview = computed(() => v.value?.metrics.llm_review)
const reviewLabels = { pass: '검사 통과', caution: '검토 필요', fail: '위반 항목 있음' }
const reviewLevels = { info: '참고', caution: '주의', violation: '위반' }
function reviewCheckValue(rule, value) {
  if (value == null) return '—'
  if (rule.endsWith('(분)') && typeof value === 'number') return formatDuration(value)
  if (rule === '최소 인원') return `${value}건 미달`
  return value
}
const canReviewEngine = computed(() => v.value?.metrics.solver_contract === 'engine' && (
  (['draft', 'confirmed'].includes(v.value.status) && v.value.assignments.length) ||
  (v.value.status === 'failed' && solution.value?.assignments.length)
))
const personName = (employeeId) => people.value.find((employee) => employee.id === employeeId)?.name || '직원 #' + employeeId
// AI 검토와 계산 서버 메시지는 직원을 EMP<직원 ID>로만 쓴다. 화면에서 이름으로 바꾼다.
const named = (text) => String(text ?? '').replace(/EMP(\d+)/g, (_, id) => personName(Number(id)))
const shiftCode = (shiftId) => shifts.value.find((shift) => shift.id === shiftId)?.code || '교대 #' + shiftId
function requestEngineReview() {
  const versionId = selected.value
  run(async () => {
    const { data: result } = await api.post(
      base + 'schedules/' + id + '/versions/' + versionId + '/review/', {}, { timeout: 100000 },
    )
    const item = versions.value.find((version) => version.id === versionId)
    if (item) item.metrics.llm_review = result
  })
}
const history = ref([]),
  historyPreview = ref(null),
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
    short = 0,
    excess = 0
  for (const row of demands.value) {
    if (row.work_date < schedule.value.start_date || row.work_date > schedule.value.end_date)
      continue
    const actual = counts.get(row.work_date + '|' + row.shift_id) || 0
    target += row.target_staff
    filled += Math.min(row.target_staff, actual)
    short += Math.max(row.minimum_staff - actual, 0)
    excess += Math.max(actual - row.target_staff, 0)
  }
  return target ? { target, filled, short, excess, rate: ((filled * 100) / target).toFixed(1) } : null
})
// 한 번에 계산할 수 있는 기간은 최대 31일이다 (서버도 같은 한도로 확인한다).
const lastDay = computed(() => {
  if (!dates.value.start_date) return undefined
  const day = new Date(dates.value.start_date + 'T00:00:00Z')
  day.setUTCDate(day.getUTCDate() + 30)
  return day.toISOString().slice(0, 10)
})
const engineDiagnostics = computed(() => v.value?.metrics.engine_diagnostics)
// 계산 서버의 부족 보고: 수요 부족(자격 부족 포함)과 휴게 중 재실 부족. 이전 버전은 kind·필요 인원이 없을 수 있다.
function shortageText(kind, required, assigned, missing, role) {
  const parts = []
  if (missing) {
    parts.push(
      kind === 'break_coverage'
        ? `휴게 중 최소 재실 ${required}명 / 재실 ${assigned}명 · ${missing}명 부족`
        : required == null
          ? `${missing}명 부족`
          : `필요 ${required}명 / 배정 가능 ${assigned}명 · ${missing}명 부족`,
    )
  }
  if (role) parts.push(`필수 자격 ${role} 보유자 없음`)
  return parts.join(' · ')
}
const engineSuggestions = computed(() => {
  const counts = engineDiagnostics.value?.suggestion_counts
  if (!counts) return []
  return [
    ['고정 배정 해제 검토', counts.released_assignments],
    ['추가 근무 요청 검토', counts.extra_assignments],
    ['교대 휴게시간 수정 검토', counts.shift_adjustments],
  ].filter(([, count]) => count > 0)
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
const assignments = computed(() => v.value?.assignments || [])
// 기간 안의 공휴일과 공휴일 근무 배정 수. 엔진은 공휴일을 모르므로 법적 처리를 안내만 한다.
const holidays = ref({})
watch(
  () => [schedule.value?.start_date, schedule.value?.end_date],
  async ([start, end]) => {
    holidays.value = start ? await holidayMap(base, start, end) : {}
  },
  { immediate: true },
)
const holidayWork = computed(() => {
  const days = Object.keys(holidays.value)
  if (!days.length) return null
  const count = assignments.value.filter((a) => holidays.value[a.work_date] && !a.leave_conflict).length
  return { days: days.map((d) => Number(d.slice(5, 7)) + '/' + Number(d.slice(8)) + ' ' + holidays.value[d]), count }
})
const versionLabels = {
  confirmed: '확정', draft: '초안', failed: '계산 실패', superseded: '이전 확정', invalidated: '재검증 필요',
}
const available = computed(() =>
  people.value.filter((e) => e.is_active || assignments.value.some((a) => a.employee_id === e.id)),
)
async function load() {
  if (store.manager) {
    schedules.value = await rows('schedules/')
    if (id) {
      if (!schedule.value) throw Error('근무표를 찾을 수 없습니다.')
      const [items, previous] = await Promise.all([
        rows('schedules/' + id + '/versions/'),
        api.get(base + 'schedules/' + id + '/planning-history/'),
      ])
      versions.value = items
      historyPreview.value = previous.data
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
      '법령 규칙': summary.data.law_rules,
      '승인 규칙': summary.data.approved_rules,
    }
  }
}
const initialFailure = ref(window.history.state?.generationError || '')
onMounted(() => { if (store.manager) run(load, window.history.state?.scheduleNotice || '') })
function create() {
  run(async () => {
    const s = await write('schedules/', dates.value)
    let result
    let generationError = ''
    try {
      result = await write('schedules/' + s.id + '/generate/', {}, 'post', true)
    } catch (cause) {
      generationError = explain(cause)
    }
    await router.push({
      path: '/schedules/' + s.id,
      query: result ? { version: result.id } : {},
      state: { generationError },
    })
  })
}
function removeDraft() {
  if (!confirm('이 근무표 기간과 계산 버전을 목록에서 삭제할까요? 계산 기록은 보관됩니다.')) return
  run(async () => {
    await write('schedules/' + id + '/', {}, 'delete')
    await router.replace('/schedules')
  })
}
function removeVersion() {
  const version = v.value
  if (!version || !confirm('v' + version.version_number + ' 버전을 폐기할까요? 이 버전은 목록에서 숨겨지고 배정 기록은 보관됩니다.')) return
  run(async () => {
    await write('schedules/' + id + '/versions/' + version.id + '/', {}, 'delete')
    compare.value = null
    versions.value = versions.value.filter((item) => item.id !== version.id)
    selected.value = versions.value.find((item) => item.status === 'confirmed')?.id ??
      versions.value[0]?.id
    const query = { ...route.query }
    if (selected.value) query.version = selected.value
    else delete query.version
    if (Number(route.query.version) === version.id) {
      await router.replace({ query, state: { scheduleNotice: '선택한 버전을 폐기했습니다.' } })
    } else {
      await load()
    }
  }, '선택한 버전을 폐기했습니다.')
}
function calculate(publish) {
  if (publish && !confirm('이 버전을 확정할까요? 확정 후 변경에는 새 조율이 필요합니다.')) return
  initialFailure.value = ''
  run(
    async () => {
      if (!publish) {
        const days = new Set(historyPreview.value?.assignments.map((row) =>
          row.employee_id + ':' + row.work_date,
        ))
        for (const row of history.value) {
          const key = row.employee_id + ':' + row.work_date
          if (!row.employee_id || !row.shift_id || !row.work_date ||
              row.work_date < historyPreview.value.start_date || row.work_date > historyPreview.value.end_date)
            throw Error('직원, 교대, 근무일을 입력하세요. 근무일은 시작 전 7일 안이어야 합니다.')
          if (days.has(key)) throw Error('같은 직원과 날짜의 이력이 이미 등록되어 있습니다.')
          days.add(key)
        }
      }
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
      <div class="row list-heading">
        <h2>등록된 기간 <small>{{ schedules.length }}건</small></h2>
        <router-link to="/schedules/create" class="button push">+ 근무표 생성</router-link>
      </div>
      <p v-if="!schedules.length && !busy" class="card">등록한 근무표가 없습니다.</p>
      <div v-if="schedules.length" class="card period-list">
        <router-link v-for="s in schedules" :key="s.id" :to="'/schedules/' + s.id" class="row period">
          <strong>{{ s.start_date }} ~ {{ s.end_date }}</strong>
          <State :value="s.status" />
          <span class="push">상세 보기 →</span>
        </router-link>
      </div>
    </template>
    <template v-else-if="store.manager">
      <form class="card stack" v-if="!id" @submit.prevent="create">
        <h2>생성할 근무 기간</h2>
        <p class="muted">기간을 선택하면 직원의 계약과 근무 가능 조건에 따라 배정합니다.</p>
        <div class="row dates">
          <label>시작일<input type="date" required v-model="dates.start_date" /></label>
          <label
            >종료일 (최대 31일)<input type="date" required v-model="dates.end_date" :min="dates.start_date" :max="lastDay"
          /></label>
          <button :disabled="busy">{{ busy ? '처리 중…' : '근무표 생성' }}</button>
        </div>
      </form>
      <EmployeeAvailability
        v-if="people.length && !id"
        :base="base"
        :people="people"
        :start-date="schedule?.start_date || dates.start_date"
        :end-date="schedule?.end_date || dates.end_date"
      />
      <details v-if="!id" class="card">
        <summary>계산에 사용되는 등록 현황</summary>
        <div class="row">
          <span class="badge" v-for="(n, k) in checks" :key="k">{{ k }} {{ n }}</span>
        </div>
      </details>
      <article class="card stack" v-if="schedule">
        <p v-if="initialFailure && !busy" class="warn" role="status">
          기간을 저장했습니다. {{ initialFailure }} 설정을 확인한 뒤 이 화면에서 다시 계산하세요.
        </p>
        <div class="row">
          <h2>{{ schedule.start_date }} ~ {{ schedule.end_date }}</h2>
          <State :value="schedule.status" />
          <button
            v-if="!versions.some((item) => item.status === 'confirmed')"
            class="push"
            :disabled="busy"
            @click="calculate(false)"
          >
            새 버전 계산
          </button>
        </div>
        <div class="row version-controls" v-if="v">
          <select v-model="selected" aria-label="근무표 버전">
            <option v-for="item in versions" :key="item.id" :value="item.id">
              v{{ item.version_number }} · {{ versionLabels[item.status] || item.status }}
            </option>
          </select>
          <State v-if="v.status !== schedule.status" :value="v.status" />
          <State :value="v.solver_status" />
          <button v-if="v.finalizable" :disabled="busy" @click="calculate(true)">
            확정
          </button>
          <button v-if="canReviewEngine"
            type="button" class="secondary" :disabled="busy" @click="requestEngineReview">
            {{ engineReview ? '다시 검토' : v.status === 'failed' ? 'AI 해결안 검토' : 'AI 근무표 검토' }}
          </button>
          <button v-if="['draft', 'failed', 'invalidated'].includes(v.status) && v.solver_status !== 'NOT_RUN'"
            class="secondary" :disabled="busy" @click="removeVersion">버전 폐기</button>
          <router-link
            class="button push"
            v-if="
              !busy &&
              v.status !== 'invalidated' &&
              (v.status === 'confirmed' || v.solver_status === 'INFEASIBLE')
            "
            :to="{
              path: '/adjustments',
              query: {
                version: v.id,
                event:
                  v.status === 'confirmed' ? 'repair' : 'initial',
              },
            }"
            >조건 조율 요청</router-link
          >
        </div>
        <p v-else-if="!busy" class="muted">계산된 버전이 없습니다.</p>
        <template v-if="v">
          <dl v-if="staffing" class="stats">
            <div>
              <dt>목표 충족률</dt>
              <dd>{{ staffing.rate }}%</dd>
              <small>{{ staffing.filled }} / {{ staffing.target }}명</small>
            </div>
            <div :class="{ alert: staffing.short }">
              <dt>최소 인원 부족</dt>
              <dd>{{ staffing.short }}명</dd>
              <small>승인 휴가 충돌 제외</small>
            </div>
            <div>
              <dt>목표 초과</dt>
              <dd>{{ staffing.excess }}명</dd>
              <small>현재 수요 기준</small>
            </div>
          </dl>
          <dl v-else-if="v.metrics.coverage_percent != null" class="stats">
            <div>
              <dt>목표 충족률</dt>
              <dd>{{ v.metrics.coverage_percent }}%</dd>
            </div>
            <div :class="{ alert: v.metrics.D }">
              <dt>목표 미달</dt>
              <dd>{{ v.metrics.D }}명</dd>
            </div>
          </dl>
          <p v-if="holidayWork" class="notice" role="note">
            기간에 휴일이 있습니다 ({{ holidayWork.days.join(', ') }}) · 휴일 근무 배정 {{ holidayWork.count }}건.
            상시 5인 이상 사업장에서 법정 공휴일 근무는 근로자 동의와 휴일근로 가산수당 지급, 또는 근로자대표 서면 합의에 따른
            휴일 대체가 필요합니다. 사업장 휴일 근무는 취업규칙 등 사내 규정을 따릅니다. 근무표 계산과 AI 검토는 이 조건을 확인하지 않습니다.
          </p>
          <p v-if="v.status === 'invalidated'" class="warn">입력이 변경되었습니다. 근무표를 다시 계산하세요.</p>
          <p v-if="v.solver_status === 'UNKNOWN'" class="warn">
            제한 시간 내 판정하지 못했습니다. 조건을 확인하고 다시 계산하세요.
          </p>
          <p v-if="v.solver_status === 'INFEASIBLE'" class="warn">
            현재 조건을 모두 만족하는 배정이 없습니다. 충돌 근거를 확인하고 선택 조건을 조율하세요.
          </p>
          <section v-if="solution" class="stack">
            <h3>배정 해결안</h3>
            <p>제안 적용 가정 · 배정 {{ solution.assignment_count }}건</p>
            <ul>
              <li v-for="(row, index) in solution.leave_adjustments" :key="'leave-' + index">
                {{ row.work_date }} · {{ personName(row.employee_id) }} · {{ shiftCode(row.shift_id) }}
                {{ row.leave_request_ids.length ? '휴가 조정 검토' : '추가 배정 검토' }}
              </li>
              <li v-for="(row, index) in solution.released_assignments" :key="'release-' + index">
                {{ row.work_date }} · {{ personName(row.employee_id) }} · {{ shiftCode(row.shift_id) }} 배정 해제 검토
              </li>
              <li v-for="(row, index) in solution.shift_adjustments" :key="'shift-' + index">
                {{ shiftCode(row.shift_id) }} 휴게시간 {{ row.break_minutes }}분으로 조정 검토
              </li>
              <li v-for="(row, index) in solution.remaining_shortages" :key="'shortage-' + index">
                {{ row.work_date }} · {{ row.shift_codes.join(', ') }} ·
                {{ shortageText(row.kind, row.required_count, row.assigned_count, row.missing_count, row.missing_role) }}
              </li>
            </ul>
          </section>
          <section v-if="engineReview" class="stack">
            <div class="row">
              <h3>{{ engineReview.target === 'suggestion' ? 'AI 해결안 검토' : 'AI 근무표 검토' }}</h3>
              <span v-if="reviewLabels[engineReview.verdict]" class="badge">{{ reviewLabels[engineReview.verdict] }}</span>
            </div>
            <p>{{ named(engineReview.summary) }}</p>
            <div v-if="engineReview.checks?.length" class="scroll" tabindex="0" aria-label="근무표 규칙 판정">
              <table aria-label="근무표 규칙 판정">
                <thead>
                  <tr><th scope="col">규칙</th><th scope="col">기준</th><th scope="col">이 근무표</th><th scope="col">판정</th></tr>
                </thead>
                <tbody>
                  <tr v-for="(check, index) in engineReview.checks" :key="index">
                    <th scope="row">{{ check.rule.replace(/\(분\)$/, '') }}</th>
                    <td>{{ reviewCheckValue(check.rule, check.limit) }}</td>
                    <td>{{ reviewCheckValue(check.rule, check.actual) }}</td>
                    <td>{{ check.ok ? '통과' : '미충족' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <ul v-if="engineReview.findings.length">
              <li v-for="(finding, index) in engineReview.findings" :key="index">
                <strong>{{ reviewLevels[finding.level] }} · {{ named(finding.topic) }}</strong> {{ named(finding.detail) }}
              </li>
            </ul>
            <h4 v-if="engineReview.recommendations.length">권고</h4>
            <ul v-if="engineReview.recommendations.length">
              <li v-for="(recommendation, index) in engineReview.recommendations" :key="index">{{ named(recommendation) }}</li>
            </ul>
            <p v-if="holidayWork" class="muted">휴일 관련 조건(휴일근로 가산수당·휴일 대체)은 이 검토의 범위 밖입니다.</p>
            <p v-if="engineReview.model || engineReview.reviewed_at" class="muted">
              <span v-if="engineReview.model">{{ engineReview.model }}</span>
              <time v-if="engineReview.reviewed_at" :datetime="engineReview.reviewed_at">
                {{ engineReview.model ? ' · ' : '' }}{{ new Date(engineReview.reviewed_at).toLocaleString('ko-KR') }}
              </time>
            </p>
          </section>
        </template>
        <div class="row">
          <button class="danger push" :disabled="busy" @click="removeDraft">기간·버전 삭제</button>
        </div>
      </article>
    </template>
    <template v-else>
      <PersonalCalendar :base="base" />
      <WorkplaceUpdates :base="base" />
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
      :demands
      :start="schedule.start_date"
      :end="schedule.end_date"
      :base
    />
    <template v-if="store.manager && schedule">
      <div class="schedule-support">
        <details v-if="engineDiagnostics?.shortages.length || engineSuggestions.length" class="card" open>
          <summary>계산 서버의 부족 인원과 검토 제안</summary>
          <ul v-if="engineDiagnostics.shortages.length">
            <li v-for="(row, index) in engineDiagnostics.shortages" :key="'diagnostic-' + index">
              {{ row.work_date }} · {{ (row.shift_ids || [row.shift_id]).map(shiftCode).join(', ') }} ·
              {{ shortageText(row.kind, row.required, row.assigned, row.missing, row.role) }}
            </li>
          </ul>
          <ul v-if="engineSuggestions.length && !solution">
            <li v-for="[label, count] in engineSuggestions" :key="label">{{ label }} {{ count }}건</li>
          </ul>
          <p v-if="engineSuggestions.length" class="muted">근무 조건을 검토한 뒤 새로 계산하세요.</p>
        </details>
        <details v-if="v?.metrics.conflicts?.length" class="card" open>
          <summary>조건 충돌</summary>
          <ul>
            <li v-for="(c, index) in v.metrics.conflicts" :key="index">{{ named(typeof c === 'string' ? c : c.message) }}</li>
          </ul>
        </details>
        <details
          v-if="v?.assignments.length && versions.some((x) => x.id !== selected && x.assignments.length)"
          class="card"
        >
          <summary>이전 배정과 비교</summary>
          <select aria-label="비교 버전" v-model="compare">
            <option :value="null">기준 버전 선택</option>
            <option
              v-for="b in versions.filter((x) => x.id !== selected && x.assignments.length)"
              :value="b.id"
              :key="b.id"
            >
              v{{ b.version_number }} · {{ versionLabels[b.status] || b.status }}
            </option>
          </select>
          <p v-if="compare && compare !== selected">
            기준 → 현재 · 변경 {{ differences.length }}건
          </p>
          <p v-for="row in differences" :key="row.join('|')">
            {{ row[0] }} · {{ row[1] }} · {{ row[2] }} → {{ row[3] }}
          </p>
        </details>
        <EmployeeAvailability
          v-if="people.length"
          :base="base"
          :people="people"
          :start-date="schedule.start_date"
          :end-date="schedule.end_date"
        />
        <details class="card" v-if="historyPreview && !versions.some((item) => item.status === 'confirmed')">
          <summary>이전 근무 이력 · 확정표 {{ historyPreview.assignments.length }}건<span v-if="history.length"> · 직접 입력 {{ history.length }}건</span></summary>
          <p class="muted">{{ historyPreview.start_date }} ~ {{ historyPreview.end_date }}</p>
          <template v-if="historyPreview.manual_supported">
            <p class="muted">기존 확정표의 배정은 자동으로 가져옵니다. 이전 7일에 빠진 근무가 있을 때만 추가하세요.</p>
            <div class="row" v-for="(h, i) in history" :key="i">
              <select aria-label="이력 직원" v-model="h.employee_id">
                <option :value="null" disabled>직원 선택</option>
                <option v-for="e in people.filter((x) => x.is_active)" :key="e.id" :value="e.id">{{ e.name }}</option>
              </select>
              <input aria-label="이력 근무일" type="date" v-model="h.work_date" :min="historyPreview.start_date" :max="historyPreview.end_date" />
              <select aria-label="이력 교대" v-model="h.shift_id">
                <option :value="null" disabled>교대 선택</option>
                <option v-for="s in shifts" :key="s.id" :value="s.id">{{ s.code }}</option>
              </select>
              <button class="secondary" @click="history.splice(i, 1)">제외</button>
            </div>
            <button class="secondary" :disabled="busy || !people.some((e) => e.is_active) || !shifts.length"
              @click="history.push({ employee_id: null, shift_id: null, work_date: '' })">
              누락 이력 추가
            </button>
          </template>
          <p v-else class="muted">선택 기간 안의 배정만 계산합니다.</p>
        </details>
      </div>
    </template>
  </div>
</template>
<style scoped>
.list-heading small { margin-left: 6px; }
.period-list { padding: 0; }
.period {
  padding: 14px clamp(12px, 2vw, 22px);
  color: var(--navy);
}
.period + .period { border-top: 1px solid var(--line); }
.period:hover { background: var(--hover); text-decoration: none; }
.period:first-child { border-radius: 15px 15px 0 0; }
.period:last-child { border-radius: 0 0 15px 15px; }
.period:only-child { border-radius: inherit; }
.period .push { color: var(--blue); font-size: 13px; }
.dates { align-items: end; }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 0; }
.stats > div { border: 1px solid var(--line); border-radius: 12px; padding: 12px 16px; background: var(--raised); }
.stats dt { color: var(--muted); font-size: 13px; font-weight: 600; }
.stats dd { margin: 2px 0 0; font-size: 26px; font-weight: 700; color: var(--navy); }
.stats small { color: var(--muted); font-size: 12px; }
.stats .alert { background: var(--red-soft); border-color: transparent; }
.stats .alert dd { color: var(--red-ink); }
.notice { margin: 0; padding: 12px 16px; border-radius: 12px; background: var(--amber-soft); color: var(--amber-ink); font-size: 14px; }
.version-controls {
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.schedule-support {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  align-items: start;
}
.schedule-support details { min-width: 0; padding: 14px 18px; }
.schedule-support details[open] { grid-column: 1 / -1; }
@media (max-width: 640px) {
  .schedule-support { grid-template-columns: minmax(0, 1fr); }
  .dates label { flex: 1 1 110px; }
  .dates > button { flex: 1 0 100%; }
}
</style>
