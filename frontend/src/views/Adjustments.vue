<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { useWork } from '../work'
import State from '../components/State.vue'
import Feedback from '../components/Feedback.vue'
import { fields } from '../records'
const { store, base, busy, error, note, run, write, rows } = useWork()
const route = useRoute(),
  router = useRouter(),
  aid = Number(route.params.id)
const requests = ref([]),
  selected = ref(null),
  employees = ref([]),
  shifts = ref([]),
  leaves = ref([]),
  versions = ref([]),
  consents = ref([])
const form = ref({
  base_version_id: Number(route.query.version) || null,
  event_type: route.query.event || 'initial',
  user_request: '',
})
const pending = ref(!store.user.mock && route.query.pending === '1')
const preapproval = computed(() => selected.value?.event_parameters.review_pending === true)
const leaveChoices = computed(() =>
  leaves.value.filter((item) => item.status === (pending.value ? 'pending' : 'approved')),
)
const absence = ref({}),
  leaveId = ref(Number(route.query.leave) || null),
  message = ref(''),
  calculation = ref(null)
const calculationLabels = {
  unchanged: '변경 필요 없음',
  regenerate: '새 근무표 생성 가능',
  undetermined: '판정 보류',
  infeasible: '조건을 충족하는 대안 없음',
}
const labels = {
  initial: '최초 생성 실패',
  absence: '긴급 결근',
  leave: '휴가 조율',
  repair: '확정표 재조율',
}
const kinds = fields.preferences.find((f) => f[0] === 'request_type')[2]
const valid = computed(() =>
  versions.value.filter(
    (v) =>
      v.status !== 'invalidated' &&
      (form.value.event_type === 'initial'
        ? v.solver_status === 'INFEASIBLE'
        : (form.value.event_type === 'leave' && pending.value && v.finalizable) ||
          v.status === 'confirmed' ||
          (store.user.mock && v.solver_status === 'NOT_RUN' && form.value.event_type !== 'repair')),
  ),
)
const shift = (id) => (id ? shifts.value.find((s) => s.id === id)?.code || '#' + id : '휴무')
const employee = (id) => employees.value.find((e) => e.id === id)?.name || '#' + id
const prefix = 'adjustments/' + aid + '/'
async function load() {
  shifts.value = await rows('shifts/')
  if (!store.manager) {
    consents.value = await rows('my-consents/')
    return
  }
  employees.value = await rows('employees/')
  if (aid) {
    selected.value = (await api.get(base + prefix)).data
    return
  }
  requests.value = await rows('adjustments/?summary=1')
  leaves.value = await rows('leaves/')
  versions.value = (await rows('schedule-options/')).map((v) => ({
    ...v,
    period: v.start_date + ' ~ ' + v.end_date,
  }))
  if (form.value.event_type === 'leave' && leaveId.value && !form.value.base_version_id) {
    const item = leaveChoices.value.find((l) => l.id === leaveId.value)
    if (item) {
      const start = Date.parse(item.start_at),
        end = Date.parse(item.end_at)
      const candidates = valid.value.filter((v) => {
        const { start_date: first, end_date: last } = v
        if (item.provisional_shifts.length)
          return item.provisional_shifts.every((r) => r.work_date >= first && r.work_date <= last)
        return (
          Date.parse(first + 'T00:00:00+09:00') < end &&
          Date.parse(last + 'T00:00:00+09:00') + 86400000 > start
        )
      })
      if (candidates.length === 1) form.value.base_version_id = candidates[0].id
    }
  }
}
onMounted(() => run(load))
function resetLeave() {
  form.value.base_version_id = null
  leaveId.value = null
}
function create() {
  run(async () => {
    const data = {
      ...form.value,
      event_parameters:
        form.value.event_type === 'absence'
          ? absence.value
          : form.value.event_type === 'leave' && pending.value
            ? { review_pending: true }
            : {},
      leave_request_id: form.value.event_type === 'leave' ? leaveId.value : null,
    }
    const a = await write('adjustments/', data)
    await router.push('/adjustments/' + a.id)
  })
}
function act(action, proposal) {
  if (
    action === 'finalize' &&
    !proposal.mock &&
    !confirm(
      preapproval.value
        ? '동의 내용과 일치하면 휴가를 승인하고 연차를 차감한 뒤 새 버전을 함께 확정할까요?'
        : '재계산 결과가 동의 내용과 일치하면 새 버전을 확정할까요?',
    )
  )
    return
  run(async () => {
    message.value = ''
    calculation.value = null
    const path = prefix + (proposal ? 'proposals/' + proposal.id + '/' : '') + action + '/'
    const result = await write(
      path,
      proposal
        ? {
            proposal_hash: proposal.proposal_hash,
            ...(action === 'finalize' && preapproval.value ? { approve_leave: true } : {}),
          }
        : {},
      'post',
      action !== 'select',
    )
    calculation.value = result.calculation || null
    message.value =
      result.message ||
      (action === 'finalize' && result.status === 'proposed'
        ? '동의한 조건과 결과가 달라 새 대안 선택과 재동의가 필요합니다.'
        : '')
    await load()
  })
}
function respond(c, decision) {
  if (!confirm(decision === 'accepted' ? '위 변경 내용에 동의할까요?' : '변경 요청을 거절할까요?'))
    return
  run(async () => {
    await write('adjustments/' + c.request_id + '/proposals/' + c.proposal_id + '/consent/', {
      decision,
      proposal_hash: c.proposal_hash,
    })
    await load()
  }, '응답을 기록했습니다.')
}
</script>
<template>
  <div class="stack">
    <Feedback :busy :error :note />
    <p class="warn" v-if="store.user.mock">
      모의 응답 모드 · 합성 자료로 조율 과정을 시연합니다. 실제 최적화와 근무표 확정은 진행되지
      않습니다.
    </p>
    <template v-if="!store.manager">
      <p class="card" v-if="!consents.length && !busy">확인할 동의 요청이 없습니다.</p>
      <article class="card stack" v-for="c in consents" :key="c.id">
        <h2>
          조율 요청 #{{ c.request_id }} · <State :value="c.status" />
          {{ c.mock ? '모의 대안' : '' }}
        </h2>
        <p>{{ c.explanation }}</p>
        <p v-if="c.status === 'pending'" class="muted">
          동의하면 관리자가 아래 조건으로 재계산할 수 있습니다. 결과가 달라지면 새 동의가
          필요합니다.
        </p>
        <p v-for="r in c.changes" :key="r.work_date">
          {{ r.work_date }} · {{ shift(r.old_shift_id) }} → {{ shift(r.new_shift_id) }}
        </p>
        <p v-for="r in c.preferences" :key="r.id">
          선호 제외 · {{ r.work_date }} {{ kinds[r.request_type] }} {{ shift(r.shift_id) }}
        </p>
        <p v-for="leave in c.leaves" :key="'leave-' + leave.id">
          동의 후 확정 시 {{ leave.start_at.slice(0, 10) }} 승인 휴가 취소 및 연차 복구
        </p>
        <details v-if="c.assignments.length">
          <summary>변경 후 내 배정 {{ c.assignments.length }}건</summary>
          <p v-for="r in c.assignments" :key="r.work_date">
            {{ r.work_date }} · {{ shift(r.shift_id) }}
          </p>
        </details>
        <div class="row" v-if="c.status === 'pending' && c.proposal_hash">
          <button :disabled="busy" @click="respond(c, 'accepted')">동의</button>
          <button class="danger" :disabled="busy" @click="respond(c, 'rejected')">거절</button>
        </div>
      </article>
    </template>
    <template v-else-if="!aid">
      <form class="card stack" @submit.prevent="create">
        <h2>조건 조율 요청</h2>
        <div class="grid">
          <label
            >발생 사유<select v-model="form.event_type" @change="form.base_version_id = null">
              <option v-for="(label, k) in labels" :key="k" :value="k">
                {{ k === 'leave' && store.user.mock ? '승인 휴가' : label }}
              </option>
            </select></label
          >
          <label
            >기준 버전<select required v-model="form.base_version_id">
              <option :value="null">버전 선택</option>
              <option v-for="v in valid" :key="v.id" :value="v.id">
                #{{ v.id }} · {{ v.period }} · v{{ v.version_number }} ·
                {{
                  v.status === 'confirmed'
                    ? '확정'
                    : v.finalizable
                      ? '분석용 초안'
                      : v.solver_status
                }}
              </option>
            </select></label
          >
          <template v-if="form.event_type === 'absence'">
            <label
              >결근 직원<select required v-model="absence.employee_id">
                <option v-for="e in employees.filter((e) => e.is_active)" :key="e.id" :value="e.id">
                  {{ e.name }}
                </option>
              </select></label
            >
            <label>결근일<input type="date" required v-model="absence.work_date" /></label>
          </template>
          <label v-if="form.event_type === 'leave' && !store.user.mock"
            >검토 단계
            <select v-model="pending" @change="resetLeave">
              <option :value="false">승인 후 재조율</option>
              <option :value="true">승인 전 조율</option>
            </select></label
          >
          <label v-if="form.event_type === 'leave'"
            >{{ pending ? '대기 휴가' : '승인 휴가'
            }}<select required v-model="leaveId">
              <option v-for="l in leaveChoices" :key="l.id" :value="l.id">
                #{{ l.id }} · {{ l.employee_name }} · {{ l.start_at.slice(0, 10) }}
              </option>
            </select></label
          >
        </div>
        <p v-if="form.event_type === 'leave' && pending" class="warn">
          초안은 대안 비교까지만 가능합니다. 확정표는 직원 동의 후 관리자가 재계산과 승인을
          요청하면, 결과가 일치할 때만 차감됩니다.
        </p>
        <p v-if="form.event_type === 'leave' && store.user.mock" class="warn">
          모의 재계산은 해당 날짜와 직원에 일치하는 교환 사례가 있을 때만 가능합니다.
        </p>
        <p class="muted" v-if="!valid.length && !busy">
          해당 사유에 사용할 버전이 없습니다. <router-link to="/schedules">근무표 확인</router-link>
        </p>
        <label
          >관리자 메모 (선택, 계산에 반영되지 않음)<textarea
            v-model="form.user_request"
            maxlength="2000"
            placeholder="검토할 내용을 남기세요. 개인정보는 입력하지 마세요."
          ></textarea>
        </label>
        <div>
          <button
            :disabled="
              busy ||
              !valid.some((v) => v.id === form.base_version_id) ||
              (form.event_type === 'leave' && !leaveChoices.some((l) => l.id === leaveId))
            "
          >
            조율 요청 등록
          </button>
        </div>
      </form>
      <h2>조율 이력</h2>
      <p v-if="!requests.length && !busy" class="muted">아직 요청이 없습니다.</p>
      <router-link v-for="r in requests" :key="r.id" :to="'/adjustments/' + r.id" class="card row"
        >#{{ r.id }} · {{ labels[r.event_type] || r.event_type }} <State :value="r.status" />
        <span v-if="r.calculation_blocked_reason" class="badge">
          {{ r.leave_status === 'pending' ? '휴가 승인 대기' : '휴가 상태 확인' }}
        </span>
        <span class="muted">{{ r.user_request }}</span><span class="push"
          >대안 {{ r.proposal_count }}건 →</span
        >
      </router-link>
    </template>
    <template v-else-if="selected">
      <section class="card stack">
        <div class="row">
          <h2>#{{ aid }} · {{ labels[selected.event_type] }}</h2>
          <State :value="selected.status" /><span class="muted"
            >기준 버전 #{{ selected.base_version_id }}</span
          >
          <button class="secondary push" :disabled="busy" @click="run(load)">동의 현황 갱신</button>
        </div>
        <p>{{ selected.user_request }}</p>
        <ol class="schedule-steps" aria-label="조건 조율 진행 상태">
          <li><b>조율 요청</b><span>등록 완료</span></li>
          <li><b>대안 계산</b><span>{{ selected.proposals.length ? '결과 수신' : calculationLabels[calculation?.outcome] || '대기' }}</span></li>
          <li><b>검토 및 결정</b>
            <span v-if="calculation">기존 근무표 유지</span>
            <span v-else-if="selected.status === 'proposed'">관리자 선택 대기</span>
            <span v-else-if="selected.status === 'selected'">직원 동의 및 재계산</span>
            <State v-else :value="selected.status" />
          </li>
        </ol>
        <p v-if="selected.event_type === 'absence'">
          {{ employee(selected.event_parameters.employee_id) }} ·
          {{ selected.event_parameters.work_date }}
        </p>
        <div class="row" v-if="selected.leave_request_id">
          <span
            >{{ preapproval ? '승인 전 조율' : '휴가 신청' }} #{{ selected.leave_request_id }}</span
          >
          <State v-if="selected.leave_status" :value="selected.leave_status" />
          <router-link
            v-if="selected.leave_status"
            :to="{ path: '/leaves', query: { request: selected.leave_request_id } }"
            >신청 내역 확인</router-link
          >
        </div>
        <p v-if="selected.calculation_blocked_reason" class="warn">
          {{ selected.calculation_blocked_reason }}
        </p>
        <p v-if="selected.event_parameters.analysis_only" class="warn">
          분석용 초안입니다. 기준표 확정 후 새 조율을 요청하세요.
          <router-link to="/schedules">근무표 보기</router-link>
        </p>
        <p v-else-if="preapproval && selected.status === 'selected'" class="warn">
          재계산 결과가 일치하면 연차 차감과 새 버전 확정이 함께 처리됩니다.
        </p>
        <button
          v-if="selected.status === 'pending' && !selected.calculation_blocked_reason"
          :disabled="busy"
          @click="act('calculate')"
        >
          {{ calculation ? '다시 계산' : '대안 계산 요청' }}
        </button>
        <div v-if="calculation" class="stack" role="status">
          <p>{{ calculation.message }}</p>
          <ul v-if="calculation.reasons?.length">
            <li v-for="(reason, index) in calculation.reasons" :key="index">{{ reason }}</li>
          </ul>
          <p v-if="calculation.outcome === 'unchanged' && selected.event_type === 'repair'" class="muted">
            특정 직원의 배정을 바꾸려면 조율 이력에서 결근이나 휴가를 조건으로 지정해 요청하세요.
          </p>
        </div>
        <p v-if="message" class="warn">{{ message }}</p>
        <router-link to="/adjustments">조율 이력으로 돌아가기</router-link>
      </section>
      <section class="card stack" v-if="selected.proposals.some((p) => p.proposal_hash)">
        <h2>대안별 영향 비교</h2>
        <p
          v-if="selected.event_type === 'initial' && selected.proposals.some((p) => p.mock)"
          class="warn"
        >
          같은 합성 배정표를 사용합니다. 제외하는 선호와 동의 대상이 다릅니다.
        </p>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>대안</th>
                <th>목표 충족률</th>
                <th>목표 미달 합계</th>
                <th>남은 선호 위반 가중합</th>
                <th>동의 완료 / 대상</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in selected.proposals.filter((p) => p.proposal_hash)" :key="p.id">
                <th>{{ p.option_number }}안 · <State :value="p.status" /></th>
                <td>
                  {{
                    p.metrics.coverage_percent == null ? '미산정' : p.metrics.coverage_percent + '%'
                  }}
                </td>
                <td>{{ p.metrics.D ?? '미산정' }}</td>
                <td>{{ p.metrics.P ?? '미산정' }}</td>
                <td>
                  {{ p.consent_status.filter((c) => c.status === 'accepted').length }} /
                  {{ p.metrics.affected.length }}명
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="muted">
          교대별로 목표에 모자라는 인원을 합산합니다. 제외된 선호는 위반 가중합에서 빠지므로 아래
          변경 내역도 확인하세요.
        </p>
      </section>
      <div class="grid">
        <article class="card stack" v-for="p in selected.proposals" :key="p.id">
          <div class="row">
            <h2>대안 {{ p.option_number }}</h2>
            <State :value="p.status" /><span class="badge" v-if="p.mock">모의</span>
          </div>
          <p>{{ p.explanation || '설명이 제공되지 않았습니다.' }}</p>
          <p class="muted">
            {{
              selected.event_type === 'initial'
                ? '최초 생성 · 변경 비교 제외'
                : '배정 변경 ' + p.changed_assignments + '건 · 추가 ' + p.additional_minutes + '분'
            }}
            · 목표 미달 {{ p.metrics.D ?? '미산정' }} · 동의 대상
            {{ p.metrics.affected?.length ?? p.consent_status.length }}명
          </p>
          <p v-for="r in p.metrics.preferences" :key="r.id">
            선호 제외 · {{ employee(r.employee_id) }} {{ r.work_date }} {{ kinds[r.request_type] }}
            {{ shift(r.shift_id) }}
          </p>
          <p v-for="leave in p.metrics.leaves" :key="'leave-' + leave.id">
            {{ employee(leave.employee_id) }} · {{ leave.start_at.slice(0, 10) }} 휴가 취소 및 연차 복구 예정
          </p>
          <p v-for="r in p.changes" :key="r.employee_id + '-' + r.work_date">
            {{ employee(r.employee_id) }} · {{ r.work_date }} · {{ shift(r.old_shift_id) }} →
            {{ shift(r.new_shift_id) }}
          </p>
          <div class="row" v-for="c in p.consent_status" :key="c.employee_id">
            {{ employee(c.employee_id) }} <State :value="c.status" />
          </div>
          <details>
            <summary>지표 상세</summary>
            <pre>{{ p.metrics }}</pre>
          </details>
          <p class="muted" v-if="!p.proposal_hash">원본 합성 사례 · 선택 불가</p>
          <button
            v-else-if="
              !selected.event_parameters.analysis_only &&
              p.status === 'draft' &&
              selected.status === 'proposed'
            "
            :disabled="busy"
            @click="act('select', p)"
          >
            선택 및 동의 요청
          </button>
          <template v-if="p.status === 'selected' && selected.status === 'selected'">
            <p v-if="p.metrics.preview_verified" class="warn">모의 재계산 검증 완료 · 확정 불가</p>
            <p
              v-else-if="
                !p.consent_status.length || p.consent_status.some((c) => c.status !== 'accepted')
              "
              class="muted"
            >
              대상자 전원의 동의가 필요합니다.
            </p>
            <button v-else :disabled="busy" @click="act('finalize', p)">
              {{
                p.mock
                  ? '모의 재계산'
                  : preapproval
                    ? '재계산 후 휴가 승인·차감 및 확정'
                    : '재계산 및 일치 시 확정'
              }}
            </button>
          </template>
        </article>
      </div>
    </template>
  </div>
</template>

<style scoped>
.schedule-steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr));
  gap: 10px;
  margin: 0;
  padding-inline-start: 26px;
}
.schedule-steps li { padding-inline: 4px 12px; }
.schedule-steps li > span { display: block; margin-top: 4px; }
</style>
