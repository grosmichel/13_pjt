<script setup>
import { computed, ref, watch } from 'vue'
import { api, OBJ_LABELS, STATUS_LABELS } from '../api'
import ResultPanel from './ResultPanel.vue'
import ScheduleGrid from './ScheduleGrid.vue'

const props = defineProps({ id: { type: Number, required: true } })
const emit = defineEmits(['open', 'changed'])

const v = ref(null)
const error = ref('')
const busy = ref('')
const action = ref('repair')            // repair | leave
const picked = ref([])
const leaveResult = ref(null)
const robust = ref(null)
const policy = ref({ weekly_holiday_confirmed: false, contract_minimum_verified: false })
const preview = ref(null)               // 미리보기 중인 조율안

async function load() {
  error.value = ''
  v.value = await api.get(`/schedules/${props.id}/`)
  policy.value = {
    weekly_holiday_confirmed: v.value.input_snapshot.policy.weekly_holiday_confirmed,
    contract_minimum_verified: v.value.input_snapshot.policy.contract_minimum_verified,
  }
  picked.value = []
  leaveResult.value = null
  robust.value = null
  preview.value = null
}
watch(() => props.id, load, { immediate: true })

const shown = computed(() => preview.value
  ? { instance: preview.value.input_snapshot, result: preview.value.metrics }
  : { instance: v.value.input_snapshot, result: v.value.metrics })

function togglePick(c) {
  const i = picked.value.findIndex((p) => p.employee === c.employee && p.date === c.date)
  if (i >= 0) picked.value.splice(i, 1)
  else picked.value.push(c)
}

async function wrap(name, fn) {
  busy.value = name
  error.value = ''
  try { await fn() } catch (e) {
    const d = e.data
    error.value = d?.confirmation_blockers || d?.violations
      ? '확정 차단: ' + [...(d.violations || []), ...(d.confirmation_blockers || [])].join(' / ')
      : e.message
  } finally { busy.value = '' }
}

const confirmVersion = () => wrap('confirm', async () => {
  await api.post(`/schedules/${props.id}/confirm/`, policy.value)
  await load()
  emit('changed')
})
const runRepair = () => wrap('repair', async () => {
  await api.post(`/schedules/${props.id}/repair/`, { absences: picked.value, alternatives: 2 })
  await load()
})
const runLeave = () => wrap('leave', async () => {
  const r = await api.post(`/schedules/${props.id}/leave-review/`, { requests: picked.value })
  leaveResult.value = r
})
const decideLeave = (decision) => wrap('decide', async () => {
  await api.patch(`/leave-reviews/${leaveResult.value.id}/`, { decision })
  leaveResult.value.decision = decision
})
const adopt = (p) => wrap('adopt', async () => {
  const nv = await api.post(`/proposals/${p.id}/adopt/`, {})
  emit('changed')
  emit('open', nv.id)
})
const runRobust = () => wrap('robust', async () => {
  robust.value = await api.post(`/schedules/${props.id}/robustness/`, { p: 0.05 })
})
const remove = () => wrap('delete', async () => {
  if (!confirm('이 버전을 삭제할까요?')) return
  await api.del(`/schedules/${props.id}/`)
  emit('changed')
  emit('open', null)
})

const leaveDelta = computed(() => leaveResult.value?.analysis_result.metric_delta)
</script>

<template>
  <div v-if="v">
    <section class="panel">
      <div class="row" style="justify-content: space-between">
        <h2>
          #{{ v.id }} {{ v.title }}
          <span v-if="v.confirmed" class="badge ok">확정됨</span>
        </h2>
        <div class="row">
          <button v-if="v.parent" class="link" @click="emit('open', v.parent)">← 기준 버전 #{{ v.parent }}</button>
          <button v-if="!v.confirmed" @click="remove">삭제</button>
        </div>
      </div>
      <p v-if="preview" class="warn">
        조율안 #{{ preview.rank }} 미리보기 중 <button class="link" @click="preview = null">원본으로</button>
      </p>
      <ScheduleGrid
        :instance="shown.instance"
        :result="shown.result"
        :selectable="!preview && !!v.metrics.assignments"
        :selected="picked"
        @cell="togglePick"
      />
    </section>

    <div class="grid2">
      <section class="panel">
        <h2>결과</h2>
        <ResultPanel :result="shown.result" />
      </section>

      <section class="panel">
        <template v-if="v.metrics.assignments && !preview">
          <h2>확정</h2>
          <div v-if="!v.confirmed">
            <label class="inline"><input v-model="policy.weekly_holiday_confirmed" type="checkbox" /> 주휴일·지정 휴일 확인</label>
            <label class="inline"><input v-model="policy.contract_minimum_verified" type="checkbox" /> 계약 최소시간·소정근로 확인</label>
            <div class="row" style="margin-top: .4rem">
              <button class="primary" :disabled="!!busy" @click="confirmVersion">재검증 후 확정</button>
              <span class="small muted">revision·hard 조건을 다시 확인합니다</span>
            </div>
          </div>
          <p v-else class="ok small">{{ new Date(v.confirmed_at).toLocaleString() }} 확정</p>

          <h2 style="margin-top: 1.2rem">조율</h2>
          <div class="row">
            <label class="inline"><input v-model="action" type="radio" value="repair" /> 결근 재배정</label>
            <label class="inline"><input v-model="action" type="radio" value="leave" /> 연차 신청 분석</label>
          </div>
          <p class="small muted">근무표에서 칸을 클릭해 대상(직원·날짜)을 선택하세요.</p>
          <p class="small">
            선택: <span v-for="p in picked" :key="p.employee + p.date" class="badge bad" style="margin-right: .2rem">{{ p.employee }} {{ p.date }}</span>
            <span v-if="!picked.length" class="muted">없음</span>
          </p>
          <div class="row">
            <button v-if="action === 'repair'" class="primary" :disabled="!picked.length || !!busy" @click="runRepair">
              {{ busy === 'repair' ? '계산 중…' : 'REPAIR 재배정 + 대안 2개' }}
            </button>
            <button v-else class="primary" :disabled="!picked.length || !!busy" @click="runLeave">
              {{ busy === 'leave' ? '계산 중…' : '반영/미반영 시나리오 비교' }}
            </button>
          </div>

          <div v-if="leaveResult" style="margin-top: .8rem">
            <h3>연차 분석</h3>
            <table>
              <thead><tr><th>시나리오</th><th>상태</th><th v-for="k in ['C','W','D','P','F']" :key="k">{{ k }}</th></tr></thead>
              <tbody>
                <tr v-for="[label, r] in [['미반영', leaveResult.analysis_result.without_leave], ['반영', leaveResult.analysis_result.with_leave]]" :key="label">
                  <td>{{ label }}</td>
                  <td><span class="badge" :class="r.status">{{ STATUS_LABELS[r.status] || r.status }}</span></td>
                  <td v-for="k in ['C','W','D','P','F']" :key="k">{{ r.solution_metrics?.[k] ?? '—' }}</td>
                </tr>
                <tr v-if="leaveDelta">
                  <td>차이</td><td></td>
                  <td v-for="k in ['C','W','D','P','F']" :key="k">{{ leaveDelta[k] ?? '—' }}</td>
                </tr>
              </tbody>
            </table>
            <p class="small muted">{{ leaveResult.analysis_result.note }}</p>
            <div class="row small">
              담당자 판단:
              <button v-for="d in ['APPROVED', 'DISCUSS', 'PENDING']" :key="d" :disabled="!!busy" @click="decideLeave(d)">{{ d }}</button>
              <b v-if="leaveResult.decision">{{ leaveResult.decision }}</b>
            </div>
          </div>
        </template>

        <h2 style="margin-top: 1.2rem">조율안 / 대안</h2>
        <div v-for="r in v.adjustment_requests" :key="r.id" class="req">
          <div class="small">
            <b>{{ r.reason }}</b>
            <span class="muted"> · {{ new Date(r.created_at).toLocaleString() }}</span>
            <span v-if="r.event_parameters.absences?.length" class="muted">
              · 결근 {{ r.event_parameters.absences.map((a) => a.employee + ' ' + a.date).join(', ') }}
            </span>
            <span v-if="r.event_parameters.alternatives_reason" class="warn">
              · 대안 탐색 종료: {{ r.event_parameters.alternatives_reason }}
            </span>
          </div>
          <table>
            <thead><tr><th>#</th><th>상태</th><th v-for="k in Object.keys(OBJ_LABELS)" :key="k">{{ k }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="p in r.proposals" :key="p.id">
                <td>{{ p.rank === 0 ? '기본' : '대안 ' + p.rank }}</td>
                <td><span class="badge" :class="p.metrics.status">{{ STATUS_LABELS[p.metrics.status] || p.metrics.status }}</span></td>
                <td v-for="k in Object.keys(OBJ_LABELS)" :key="k">{{ p.metrics.solution_metrics?.[k] ?? '—' }}</td>
                <td class="row" style="flex-wrap: nowrap">
                  <button v-if="p.metrics.assignments" class="link" @click="preview = p">보기</button>
                  <button v-if="p.adopted_version" class="link" @click="emit('open', p.adopted_version)">#{{ p.adopted_version }}</button>
                  <button v-else-if="p.metrics.validation_passed" :disabled="!!busy" @click="adopt(p)">채택</button>
                </td>
              </tr>
            </tbody>
          </table>
          <p v-if="r.proposals.some((p) => p.metrics.dominated_by_base)" class="small muted">
            일부 대안은 기본 해에 지배됩니다(모든 지표가 같거나 나쁨) — 서로 다른 배정 참고용.
          </p>
        </div>
        <p v-if="!v.adjustment_requests.length" class="muted small">없음</p>

        <template v-if="v.metrics.assignments">
          <h2 style="margin-top: 1.2rem">강건성 (P1·P2)</h2>
          <button :disabled="!!busy" @click="runRobust">{{ busy === 'robust' ? '계산 중…' : '단일 결근 시험 + 이항 위험(p=0.05)' }}</button>
          <div v-if="robust" class="small" style="margin-top: .5rem">
            <p>
              시나리오 {{ robust.single_absence.total }}개 —
              <span class="ok">성공 {{ robust.single_absence.success }}</span> ·
              <span class="error">실패 {{ robust.single_absence.failure }}</span> ·
              <span class="warn">미결 {{ robust.single_absence.unresolved }}</span>
              (성공률 {{ robust.single_absence.success_rate != null ? (robust.single_absence.success_rate * 100).toFixed(1) + '%' : '—' }})
              <span v-if="robust.single_absence.truncated" class="muted">· 일부만 시험</span>
            </p>
            <table>
              <thead><tr><th>날짜</th><th>교대</th><th>n</th><th>m</th><th>P(N&lt;m)</th><th>E[부족]</th></tr></thead>
              <tbody>
                <tr v-for="r in robust.binomial_risk" :key="r.date + r.shift">
                  <td>{{ r.date }}</td><td>{{ r.shift }}</td><td>{{ r.n }}</td><td>{{ r.m }}</td>
                  <td>{{ (r.risk * 100).toFixed(2) }}%</td><td>{{ r.expected_shortage.toFixed(3) }}</td>
                </tr>
              </tbody>
            </table>
            <p class="muted">{{ robust.note }}</p>
          </div>
        </template>
        <p v-if="error" class="error">{{ error }}</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.req { border-top: 1px solid var(--line); padding-top: .5rem; margin-top: .5rem; }
</style>
