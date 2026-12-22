<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useWork } from '../work'
import { api, explain } from '../api'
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
// 엔진 충돌 문장 "YYYY-MM-DD 교대 근무: 내용(N명 부족)." 을 표 행으로 나눈다. 형식이 다르면 원문 그대로 둔다.
const conflictRows = computed(() =>
  (v.value?.metrics.conflicts || [])
    .map((text) => {
      const hit = /^(\d{4}-\d{2}-\d{2}) (\S+) 근무: (.*?)(?:\((\d+)명 부족\))?\.?$/.exec(text)
      if (!hit) return { date: '', shift: '', cause: text, short: '' }
      const [, date, shift, body, short] = hit
      const coverage = /근무군 (\d+)명 재실이 필요하지만 (\d+)명만 가능/.exec(body)
      const minimum = /필요 (\d+)명 중 (\d+)명만 배정 가능/.exec(body)
      const cause = coverage
        ? `휴게 중 근무군 인원 부족 · 필요 ${coverage[1]}명, 가능 ${coverage[2]}명`
        : minimum
          ? `최소 인원 부족 · 필요 ${minimum[1]}명, 가능 ${minimum[2]}명`
          : body
      return { date, shift: shift.replaceAll('+', ' · '), cause, short: short || '' }
    })
    .sort((a, b) => (a.date + a.shift).localeCompare(b.date + b.shift)),
)
// 생성 실패 시 엔진이 함께 계산한 해결안 (참고용)
const personName = (id) => people.value.find((e) => e.id === id)?.name || '#' + id
const shiftCode = (id) => shifts.value.find((x) => x.id === id)?.code || '#' + id
const suggestion = computed(() => {
  const raw = v.value?.metrics.suggestion
  if (!raw) return null
  // 이전 형식(추가 근무 요청)으로 저장된 버전은 휴가 조정 목록 없이 보여 준다.
  return { ...raw, leave_adjustments: raw.leave_adjustments || [] }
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
      '법령 조문': summary.data.law_articles,
      '승인 규칙': summary.data.approved_rules,
    }
  }
}
const initialFailure = ref(window.history.state?.generationError || '')
onMounted(() => run(load))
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
// AI 검토 (엔진이 규칙을 판정하고 GMS 가 의견을 씀). 직원은 서버에 ID 로만 보내고 화면에서 이름으로 바꾼다.
const review = computed(() => v.value?.metrics.llm_review || null)
const VERDICT = { pass: '문제 없음', caution: '검토 필요', fail: '규칙 위반' }
const LEVEL = { violation: '위반', caution: '주의', info: '참고' }
const named = (text) => text.replace(/\bEMP(\d+)\b/g, (_, n) => personName(Number(n)))
const minutesText = (value, rule) =>
  value == null ? '—' : rule.includes('(분)') ? (value / 60).toFixed(1).replace(/\.0$/, '') + '시간' : value
function runReview() {
  const target = v.value
  run(async () => {
    const { data } = await api.post(base + 'schedules/' + id + '/versions/' + target.id + '/review/', {}, { timeout: 130000 })
    target.metrics = { ...target.metrics, llm_review: data }
  }, 'AI 검토를 마쳤습니다.')
}
function removeDraft() {
  if (!confirm('이 근무표를 삭제할까요? 모든 버전, 배정, 조율·동의 기록이 함께 삭제되며 되돌릴 수 없습니다.')) return
  run(async () => {
    await write('schedules/' + id + '/', {}, 'delete')
    await router.replace('/schedules')
  })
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
      <form class="card stack" v-if="!id" @submit.prevent="create">
        <h2>생성할 근무 기간</h2>
        <p v-if="store.user.mock" class="warn">이 사업장에서는 가상 충돌과 조율을 시연합니다.</p>
        <p v-else>기간을 선택하면 AI가 등록된 직원의 계약과 근무 가능 조건을 확인해 자동으로 배정합니다.</p>
        <div class="row">
          <label>시작일<input type="date" required v-model="dates.start_date" /></label>
          <label
            >종료일<input type="date" required v-model="dates.end_date" :min="dates.start_date"
          /></label>
          <button :disabled="busy">{{ busy ? '처리 중…' : store.user.mock ? '모의 근무표 생성' : '근무표 생성' }}</button>
        </div>
      </form>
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
          <button v-if="!error" class="danger" :disabled="busy" @click="removeDraft">
            근무표 삭제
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
        <ol v-if="!busy" class="row schedule-steps" aria-label="선택한 근무표 버전의 진행 상태">
          <li>기간 등록 · 완료</li>
          <li>계산 · {{ !v || v.solver_status === 'NOT_RUN' ? '시작 전' : v.solver_status === 'INFEASIBLE' ? '충돌' : v.solver_status === 'UNKNOWN' ? '재시도 가능' : '결과 수신' }}</li>
          <li v-if="v?.solver_status === 'INFEASIBLE'">조건 조율 · 대안 확인</li>
          <li v-else-if="v?.status === 'invalidated'">입력 변경 · 재검증 필요</li>
          <li v-else>확정 · {{ v?.status === 'confirmed' ? '완료' : v?.finalizable ? '관리자 선택 대기' : v?.mock && v.solver_status !== 'NOT_RUN' ? '모의 결과 확정 불가' : '대기' }}</li>
        </ol>
        <details v-if="historyPreview && !versions.some((item) => item.status === 'confirmed')">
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
          <p v-else class="muted">현재 연결된 엔진은 선택 기간 안의 배정을 계산합니다. 이전 근무 이력이 필요한 계산은 지원 범위 확인이 필요합니다.</p>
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
          <div v-if="conflictRows.length" class="stack">
            <strong>조건 충돌 · {{ conflictRows.length }}건</strong>
            <div class="scroll" tabindex="0" role="region" aria-label="조건 충돌">
              <table>
                <thead>
                  <tr><th>날짜</th><th>교대</th><th>원인</th><th>부족</th></tr>
                </thead>
                <tbody>
                  <tr v-for="(row, i) in conflictRows" :key="i">
                    <td>{{ row.date || '—' }}</td>
                    <td>{{ row.shift || '—' }}</td>
                    <td>{{ row.cause }}</td>
                    <td>{{ row.short ? row.short + '명' : '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <div v-if="suggestion" class="stack">
            <strong>해결안</strong>
            <p class="muted">
              필수 조건은 그대로 지키면서 근무표를 완성하는 최소 조치입니다. 참고용이며, 실제 적용은 조건 조율에서
              대상 직원 동의를 받아 진행합니다. 조정 대상은 승인된 휴가뿐이며, 근무 불가 제출은 바꾸지 않습니다.
            </p>
            <template v-if="suggestion.leave_adjustments.length">
              <p>휴가 조정 요청 · {{ suggestion.leave_adjustments.length }}건 (휴가를 다른 날로 옮기고 이 교대에 근무)</p>
              <div class="scroll" tabindex="0" role="region" aria-label="휴가 조정 요청">
                <table>
                  <thead><tr><th>직원</th><th>휴가일</th><th>대신 근무할 교대</th><th>휴가 신청</th></tr></thead>
                  <tbody>
                    <tr v-for="(r, i) in suggestion.leave_adjustments" :key="'x' + i">
                      <td>{{ personName(r.employee_id) }}</td><td>{{ r.work_date }}</td><td>{{ shiftCode(r.shift_id) }}</td>
                      <td>{{ r.leave_request_ids.map((id) => '#' + id).join(', ') }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
            <template v-if="suggestion.released_assignments.length">
              <p>확정 배정 해제 · {{ suggestion.released_assignments.length }}건</p>
              <div class="scroll" tabindex="0" role="region" aria-label="확정 배정 해제">
                <table>
                  <thead><tr><th>직원</th><th>날짜</th><th>교대</th></tr></thead>
                  <tbody>
                    <tr v-for="(r, i) in suggestion.released_assignments" :key="'r' + i">
                      <td>{{ personName(r.employee_id) }}</td><td>{{ r.work_date }}</td><td>{{ shiftCode(r.shift_id) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
            <p v-for="(r, i) in suggestion.shift_adjustments" :key="'s' + i">
              교대 {{ shiftCode(r.shift_id) }} 휴게를 {{ r.break_minutes }}분으로 늘리기 (법정 휴게 기준)
            </p>
            <p v-if="suggestion.remaining_shortages.length" class="warn">
              위 조치 후에도 {{ suggestion.remaining_shortages.reduce((n, r) => n + r.missing_count, 0) }}명이 부족합니다
              ({{ suggestion.remaining_shortages.map((r) => r.work_date + ' ' + r.shift_codes.join('·')).join(', ') }}).
              조정할 수 있는 휴가로는 채울 수 없어 인원 충원이나 수요 조정이 필요합니다.
            </p>
            <p v-else class="muted">조치 후 근무표 배정 {{ suggestion.assignment_count }}건 · 부족 없음</p>
          </div>
          <p v-if="staffing" class="muted">
            교대별 권장 인원 충족률 {{ staffing.rate }}% ({{ staffing.filled }} / {{ staffing.target }})
            · 최소 인원 부족 합계 {{ staffing.short }}명 · 현재 수요 기준, 승인 휴가 충돌 제외
          </p>
          <p v-else-if="v.metrics.coverage_percent != null">
            권장 인원 충족률 {{ v.metrics.coverage_percent }}% · 권장 인원 미달 {{ v.metrics.D }}명
          </p>
          <div v-if="store.manager && (v.assignments.length || suggestion?.assignments?.length)" class="stack">
            <div class="row">
              <strong>AI 검토{{ v.assignments.length ? '' : ' · 해결안 적용 근무표' }}</strong>
              <span v-if="review" class="badge">{{ VERDICT[review.verdict] }}</span>
              <button class="secondary push" :disabled="busy" @click="runReview">
                {{ review ? '다시 검토' : 'AI 검토 실행' }}
              </button>
            </div>
            <p class="muted">
              엔진이 법정·사내 규칙을 직접 판정하고, AI(GMS)가 그 결과로 공정성과 운영 위험을 한 번 더 살핍니다.
              <template v-if="!v.assignments.length">
                생성에 실패한 버전은 실패 원인과, 위 해결안을 적용한다고 가정한 근무표를 검토합니다. 해결안은 동의 전 제안이라
                '문제 없음'으로 판정하지 않습니다.
              </template>
              직원 이름은 보내지 않습니다. 참고 의견이며 법률 자문이 아닙니다.
            </p>
            <template v-if="review">
              <p>{{ named(review.summary) }}</p>
              <div class="scroll" tabindex="0" role="region" aria-label="규칙 판정">
                <table>
                  <thead><tr><th>규칙</th><th>기준</th><th>이 근무표</th><th>판정</th></tr></thead>
                  <tbody>
                    <tr v-for="c in review.checks" :key="c.rule">
                      <td>{{ c.rule.replace('(분)', '') }}</td>
                      <td>{{ minutesText(c.limit, c.rule) }}</td>
                      <td>{{ minutesText(c.actual, c.rule) }}{{ c.rule === '최소 인원' ? '건 미달' : '' }}</td>
                      <td>{{ c.ok ? '통과' : '위반' }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <ul v-if="review.findings.length">
                <li v-for="(f, i) in review.findings" :key="i">
                  <strong>[{{ LEVEL[f.level] }}] {{ f.topic }}</strong> — {{ named(f.detail) }}
                  <span v-if="f.employees.length" class="muted">
                    ({{ f.employees.map(named).join(', ') }})
                  </span>
                </li>
              </ul>
              <p v-if="review.recommendations.length"><strong>권고</strong></p>
              <ul v-if="review.recommendations.length">
                <li v-for="(r, i) in review.recommendations" :key="i">{{ named(r) }}</li>
              </ul>
              <p class="muted">
                {{ review.model }} · {{ new Date(review.reviewed_at).toLocaleString() }}
                <template v-if="review.result_hash !== v.metrics.result_hash"> · 이전 배정 기준 결과</template>
              </p>
            </template>
          </div>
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
