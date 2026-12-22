<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRoute } from 'vue-router'
import { useWork } from '../work'
import Feedback from '../components/Feedback.vue'
import State from '../components/State.vue'
import LeaveApplication from '../components/LeaveApplication.vue'
import { formatDuration } from '../duration'
const { store, busy, error, note, run, write, rows } = useWork()
const grants = ref([]),
  leaves = ref([]),
  employees = ref([])
const shifts = ref([]),
  applicationKey = ref(0),
  grant = ref({ granted_minutes: 480 }),
  result = ref(null)
const filter = ref(null)
const route = useRoute()
const focus = ref(Number(route.query.request) || null)
const statusFilter = ref(route.query.status === 'pending' ? 'pending' : '')
const shown = computed(() =>
  visible(leaves.value).filter(
    (item) =>
      (!focus.value || item.id === focus.value) &&
      (!statusFilter.value || item.status === statusFilter.value),
  ),
)
const draftForm = ref(null)
const linked = ref(null)
const preparation = ref({ start_date: '', end_date: '' })
const prepared = ref(null)
function resetDraft() {
  linked.value = null
  prepared.value = null
}
const shiftCodes = computed(() => Object.fromEntries(shifts.value.map((s) => [s.id, s.code])))
// 한국 날짜 기준. 종료 시각이 자정이면 전날까지의 기간을 사용한다.
function selectPeriod(item) {
  const dayOf = (ms) => new Date(ms + 9 * 3600000).toISOString().slice(0, 10)
  const dates = item.provisional_shifts.map((s) => s.work_date).sort()
  preparation.value = {
    start_date: dates[0] || dayOf(new Date(item.start_at).getTime()),
    end_date: dates.at(-1) || dayOf(new Date(item.end_at).getTime() - 1),
  }
  prepared.value = null
  linked.value = item.id
  draftForm.value.open = true
  draftForm.value.scrollIntoView({ block: 'center', behavior: 'smooth' })
}
function prepareDraft() {
  run(async () => {
    prepared.value = null
    const { start_date, end_date } = preparation.value
    if (!start_date || !end_date || start_date > end_date) throw Error('분석 기간을 확인하세요.')
    const schedules = await rows('schedules/')
    const overlaps = schedules.filter((s) => s.start_date <= end_date && s.end_date >= start_date)
    let schedule = overlaps.find((s) => s.start_date <= start_date && s.end_date >= end_date)
    if (overlaps.length && !schedule)
      throw Error('기존 근무표와 일부 기간이 겹칩니다. 기존 기간을 확인하세요.')
    if (!schedule) schedule = await write('schedules/', { start_date, end_date })
    const versions = (await rows('schedule-options/')).filter((v) => v.schedule_id === schedule.id)
    if (versions.some((v) => v.status === 'confirmed'))
      throw Error('확정표가 있습니다. 기존 근무표를 기준으로 분석하세요.')
    const version = await write(
      `schedules/${schedule.id}/generate/`,
      { historical_assignments: [] },
      'post',
      true,
    )
    prepared.value = { ...version, schedule_id: schedule.id }
  }, '계산 응답을 확인하세요. 실제 검증된 초안만 영향 분석에 사용됩니다.')
}
const visible = (items) => items.filter((i) => !filter.value || i.employee_id === filter.value)
const day = ref(new Date(Date.now() + 9 * 3600000).toISOString().slice(0, 10))
const balance = computed(() =>
  visible(grants.value)
    .filter((g) => g.granted_date <= day.value && g.expiry_date >= day.value)
    .reduce((s, g) => s + g.balance_minutes, 0),
)
const time = (value) =>
  new Date(value).toLocaleString('ko-KR', {
    timeZone: 'Asia/Seoul',
    dateStyle: 'medium',
    timeStyle: 'short',
  })
async function load() {
  const [ledger, requests, types, staff] = await Promise.all([
    rows('leave-grants/'),
    rows('leaves/'),
    rows('shifts/'),
    store.manager ? rows('employees/') : [],
  ])
  grants.value = ledger
  leaves.value = requests
  shifts.value = types
  employees.value = staff
}
onMounted(() => run(load))
function save(isGrant, body) {
  run(
    async () => {
      result.value = null
      await write(isGrant ? 'leave-grants/' : 'leaves/', isGrant ? grant.value : body)
      if (isGrant) grant.value = { granted_minutes: 480 }
      else applicationKey.value++
      focus.value = null
      statusFilter.value = ''
      await load()
    },
    isGrant ? '연차를 부여했습니다.' : '승인을 요청했습니다.',
  )
}
function review(item, action) {
  let reason = ''
  if (['reject', 'cancel'].includes(action)) {
    reason = prompt('처리 사유를 입력하세요.', store.manager ? '' : '본인 철회')?.trim()
    if (!reason) return
  } else if (action === 'approve' && !confirm('연차를 승인하고 잔여량에서 차감할까요?')) return
  run(
    async () => {
      result.value = null
      result.value = await write('leaves/' + item.id + '/' + action + '/', { reason }, 'post', true)
      if (action !== 'analyze') prepared.value = null
      await load()
    },
    action === 'analyze' ? '영향 분석 결과를 확인하세요.' : '처리 내역을 저장했습니다.',
  )
}
</script>
<template>
  <div class="stack">
    <Feedback :busy :error :note />
    <section class="card stack">
      <div class="row">
        <label v-if="store.manager"
          >대상 직원<select v-model="filter">
            <option :value="null">사업장 전체</option>
            <option v-for="e in employees" :key="e.id" :value="e.id">{{ e.name }}</option>
          </select></label
        >
        <label>잔여량 기준일<input type="date" v-model="day" /></label>
        <h2 class="push">
          {{ store.manager && !filter ? '사업장 전체 잔여 합계' : '유효 잔여량' }}
          {{ formatDuration(balance) }}
        </h2>
      </div>
      <p v-if="!balance && grants.length && !busy" class="muted">
        기준일에 유효한 잔여량이 없습니다. 아래 부여 기간과 사용 기록을 확인하세요.
      </p>
      <details v-if="store.manager">
        <summary>+ 연차 부여</summary>
        <form class="row" @submit.prevent="save(true)">
          <label
            >직원<select required v-model="grant.employee_id">
              <option v-for="e in employees.filter((e) => e.is_active)" :key="e.id" :value="e.id">
                {{ e.name }}
              </option>
            </select></label
          >
          <label
            >부여량 (분)<input type="number" min="1" required v-model="grant.granted_minutes"
          /></label>
          <label>부여일<input type="date" required v-model="grant.granted_date" /></label>
          <label>만료일<input type="date" required v-model="grant.expiry_date" /></label>
          <button :disabled="busy">부여</button>
        </form>
      </details>
      <LeaveApplication v-else :key="applicationKey" :shifts :busy @submit="save(false, $event)" />
    </section>
    <details v-if="store.manager" ref="draftForm" class="card">
      <summary>예정표 없는 기간의 분석용 초안 {{ linked ? ' · 신청 #' + linked : '' }}</summary>
      <div class="stack">
        <p class="muted">
          기존 기간을 재사용하거나 새 기간을 등록합니다. 이력이 필요하면 근무표 상세에서 계산하세요.
          초안은 휴가 승인·차감에 사용되지 않습니다.
        </p>
        <form class="row" @submit.prevent="prepareDraft">
          <label
            >시작일<input
              type="date"
              required
              v-model="preparation.start_date"
              @input="resetDraft()"
          /></label>
          <label
            >종료일<input
              type="date"
              required
              :min="preparation.start_date"
              v-model="preparation.end_date"
              @input="resetDraft()"
          /></label>
          <button :disabled="busy">
            분석용 초안 생성
          </button>
        </form>
        <div v-if="prepared" class="stack">
          <p>
            계산 결과 · <State :value="prepared.solver_status" />
          </p>
          <router-link :to="'/schedules/' + prepared.schedule_id"
            >근무표 및 검증 결과 확인</router-link
          >
          <router-link
            v-if="prepared.solver_status === 'INFEASIBLE'"
            :to="{ path: '/adjustments', query: { event: 'initial', version: prepared.id } }"
            >최초 생성 실패 조율 화면</router-link
          >
          <router-link
            v-if="linked && prepared.finalizable"
            :to="{
              path: '/adjustments',
              query: { event: 'leave', pending: 1, leave: linked, version: prepared.id },
            }"
            >이 초안으로 휴가 대안 비교</router-link
          >
        </div>
      </div>
    </details>
    <article class="card stack" v-if="result">
      <h2>신청 #{{ result.leave_request_id }} · <State :value="result.status" /></h2>
      <p>{{ result.balance_date }} 기준 잔여 {{ formatDuration(result.balance_minutes) }}</p>
      <div v-if="result.analysis?.basis" class="stack">
        <p>
          산정 기준
          {{
            { synthetic: '기준표 초안', demo: '기준표 초안', confirmed: '확정표', missing: '산정 자료 없음' }[
              result.analysis.basis
            ]
          }}
          <span v-if="result.analysis.work_minutes != null">
            · 근로 {{ formatDuration(result.analysis.work_minutes) }}</span
          >
        </p>
        <p v-if="result.analysis.shortage == null" class="warn">
          예정 배정이 없어 부족 인원을 산정할 수 없습니다. 초안을 준비한 뒤 다시 분석하세요.
        </p>
        <p v-else class="warn">
          대체 투입 전 교대별 최소 인원 부족 추정치입니다. 개별 신청
          {{ result.analysis.shortage }}명<span v-if="result.analysis.combined_shortage != null">
            · 동시 신청 {{ result.analysis.combined_shortage }}명</span
          >. 승인 여부는 관리자가 판단합니다.
        </p>
        <p v-for="(c, i) in result.analysis.conflicts" :key="i">
          {{ c.work_date }} · {{ c.shift_code }} · 남은 인원 {{ c.remaining_staff }}명 / 최소
          {{ c.minimum_staff }}명
        </p>
        <p v-if="result.analysis.engine?.reason" class="muted">
          {{ result.analysis.engine.reason }}
        </p>
        <div class="row" v-else-if="result.analysis.engine?.individual">
          <span>개별 신청</span><State :value="result.analysis.engine.individual.solver_status" />
          <span>동시 신청</span><State :value="result.analysis.engine.combined.solver_status" />
          <router-link
            :to="{
              path: '/adjustments',
              query: {
                event: 'leave',
                pending: 1,
                leave: result.leave_request_id,
                version: result.analysis.engine.base_version_id,
              },
            }"
            >승인 전 대안 비교</router-link
          >
        </div>
        <p v-if="result.analysis.engine?.basis === 'temporary_draft'" class="warn">
          분석용 초안입니다. 휴가 승인이나 차감의 근거가 아닙니다.
        </p>
      </div>
    </article>
    <section class="card stack">
      <div class="row">
        <h2>신청 내역 · {{ shown.length }}건</h2>
        <button v-if="focus" class="secondary" @click="focus = null">
          신청 #{{ focus }} · 전체 보기
        </button>
        <select aria-label="신청 상태" v-model="statusFilter" class="push">
          <option value="">전체 상태</option>
          <option value="pending">대기</option>
          <option value="approved">승인</option>
          <option value="rejected">반려</option>
          <option value="cancelled">취소</option>
        </select>
      </div>
      <p v-if="!shown.length && !busy" class="muted">신청 내역이 없습니다.</p>
      <article v-for="item in shown" :key="item.id" class="entry">
        <div class="row">
          <strong>#{{ item.id }} · {{ item.employee_name }}</strong
          ><State :value="item.status" /><span
            >{{ item.estimated && item.status === 'pending' ? '사전 신청 · 예상 ' : ''
            }}{{ formatDuration(item.requested_minutes) }}</span
          >
          <div class="push row" v-if="store.manager && item.status === 'pending'">
            <details class="inspect">
              <summary>검토</summary>
              <div class="stack">
                <button class="secondary" :disabled="busy" @click="selectPeriod(item)">
                  신청 기간으로 초안 준비
                </button>
                <button :disabled="busy" class="secondary" @click="review(item, 'analyze')">
                  영향 분석
                </button>
                <router-link
                  class="button secondary"
                  :to="{ path: '/adjustments', query: { event: 'leave', pending: 1, leave: item.id } }"
                  >승인 전 조율</router-link
                >
              </div>
            </details>
            <button :disabled="busy" @click="review(item, 'approve')">승인</button>
            <button :disabled="busy" class="danger" @click="review(item, 'reject')">반려</button>
          </div>
          <button
            :disabled="busy"
            class="danger push"
            v-else-if="store.manager ? item.status === 'approved' : item.status === 'pending'"
            @click="review(item, 'cancel')"
          >
            {{ store.manager ? '승인 취소' : '신청 철회' }}
          </button>
        </div>
        <p>{{ time(item.start_at) }} ~ {{ time(item.end_at) }}</p>
        <router-link
          v-if="store.manager && item.status === 'approved'"
          :to="{ path: '/adjustments', query: { event: 'leave', leave: item.id } }"
          >이 휴가로 근무표 조율 →</router-link
        >
        <details v-if="item.estimated" class="basis">
          <summary>사전 신청 근거 · 예상 교대 {{ item.provisional_shifts.length }}건</summary>
          <div class="row">
            <span v-for="r in item.provisional_shifts" :key="r.work_date" class="badge"
              >{{ r.work_date }} · {{ shiftCodes[r.shift_id] || '#' + r.shift_id }} 시작</span
            >
          </div>
          <p v-for="(m, d) in item.daily_minutes" :key="d" class="muted">
            사용일 {{ d }} · 휴게 제외 {{ formatDuration(m) }}
          </p>
        </details>
        <p class="muted" v-if="item.reason">{{ item.reason }}</p>
      </article>
    </section>
    <section class="card stack">
      <h2>부여 및 사용 기록</h2>
      <p v-if="!visible(grants).length && !busy" class="muted">부여 내역이 없습니다.</p>
      <details v-for="g in visible(grants)" :key="g.id">
        <summary>
          {{ g.employee_name }} · {{ g.granted_date }} ~ {{ g.expiry_date }} ·
          {{ formatDuration(g.balance_minutes) }} / {{ formatDuration(g.granted_minutes) }}
          <span class="badge" v-if="day < g.granted_date || day > g.expiry_date">기준일 외</span>
        </summary>
        <p v-if="!g.transactions.length">사용 내역이 없습니다.</p>
        <p v-for="t in g.transactions" :key="t.id">
          {{ time(t.created_at) }} · 신청 #{{ t.request_id }} ·
          {{ t.amount_minutes > 0 ? '복구' : '사용' }} {{ formatDuration(Math.abs(t.amount_minutes)) }}
        </p>
      </details>
    </section>
  </div>
</template>
<style scoped>
.entry {
  border-top: 1px solid var(--line);
  padding-top: 14px;
}
.basis {
  margin-top: 10px;
  font-size: 14px;
}
.entry p {
  margin-top: 6px;
}
.inspect { position: relative; }
.inspect summary {
  cursor: pointer;
  padding: 8px 14px;
  border-radius: 10px;
  background: var(--blue-soft);
  color: var(--blue-ink);
  font-weight: 600;
  list-style: none;
}
.inspect[open] > .stack {
  position: absolute;
  right: 0;
  z-index: 5;
  margin-top: 6px;
  padding: 10px;
  min-width: 210px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--panel);
  box-shadow: 0 8px 24px #10254126;
}
</style>
