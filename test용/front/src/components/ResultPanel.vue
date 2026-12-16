<script setup>
import { OBJ_LABELS, STATUS_LABELS } from '../api'

defineProps({ result: { type: Object, required: true } })
</script>

<template>
  <div>
    <div class="row">
      <span class="badge" :class="result.status">{{ STATUS_LABELS[result.status] || result.status }}</span>
      <span class="badge" :class="result.validation_passed ? 'ok' : 'bad'">
        검증 {{ result.validation_passed ? '통과' : '실패' }}
      </span>
      <span class="badge" :class="result.confirmable ? 'ok' : 'warn'">
        {{ result.confirmable ? '확정 가능' : '확정 차단' }}
      </span>
      <span class="small muted">
        {{ result.run_parameters?.solver }} · {{ result.runtime_ms }}ms · seed {{ result.run_parameters?.seed }}
        · rev {{ result.input_revision }}
      </span>
    </div>
    <p v-if="result.status === 'FEASIBLE'" class="small warn">
      시간 내 최적성을 증명하지 못했습니다. 이후 단계는 실행되지 않았습니다.
    </p>

    <h3 style="margin-top: .8rem">사전식 단계 ({{ result.objective_order.join(' → ') }})</h3>
    <table>
      <thead><tr><th>지표</th><th>상태</th><th>값</th><th>bound</th></tr></thead>
      <tbody>
        <tr v-for="s in result.stages" :key="s.name">
          <td>{{ s.name }} <span class="muted small">{{ OBJ_LABELS[s.name] }}</span></td>
          <td><span class="badge" :class="s.status">{{ STATUS_LABELS[s.status] || s.status }}</span></td>
          <td>{{ s.value ?? '—' }}</td>
          <td>{{ s.bound ?? '—' }}</td>
        </tr>
        <tr v-if="!result.stages.length">
          <td colspan="4" class="muted small">단계 없음 (휴리스틱/완전탐색은 계산값만 표시)</td>
        </tr>
      </tbody>
    </table>

    <div v-if="result.solution_metrics" style="margin-top: .8rem">
      <h3>독립 재계산 지표</h3>
      <div class="row">
        <span v-for="(label, k) in OBJ_LABELS" :key="k" class="metric">
          <b>{{ result.solution_metrics[k] ?? '—' }}</b>
          <span class="small muted">{{ k }} {{ label }}</span>
        </span>
      </div>
      <p v-if="result.solution_metrics.detail?.C_forced != null" class="small muted">
        변경 중 강제(결근) {{ result.solution_metrics.detail.C_forced }}건 ·
        자발적 조율 {{ result.solution_metrics.detail.C_voluntary }}건
      </p>
    </div>

    <div v-if="result.violations?.length" class="error">
      <h3>위반</h3>
      <ul class="plain"><li v-for="v in result.violations" :key="v">{{ v }}</li></ul>
    </div>
    <div v-if="result.input_errors?.length" class="error">
      <h3>입력 오류</h3>
      <ul class="plain"><li v-for="v in result.input_errors" :key="v">{{ v }}</li></ul>
    </div>
    <div v-if="result.failure_reasons?.length" class="error">
      <h3>휴리스틱 실패 사유</h3>
      <ul class="plain"><li v-for="v in result.failure_reasons" :key="v">{{ v }}</li></ul>
    </div>
    <div v-if="result.confirmation_blockers?.length" class="warn">
      <h3>확정 차단 사유</h3>
      <ul class="plain"><li v-for="v in result.confirmation_blockers" :key="v">{{ v }}</li></ul>
    </div>

    <div v-if="result.diagnosis" class="diag">
      <h3>불가능 진단</h3>
      <p class="small muted">진단 결과는 배정 가능한 추천안이 아니며 확정할 수 없습니다.</p>
      <div v-if="result.diagnosis.pre_diagnosis.length">
        <b class="small">사전진단 (필요조건 위반)</b>
        <ul class="plain small">
          <li v-for="(p, i) in result.diagnosis.pre_diagnosis" :key="i">
            {{ p.type }} {{ p.date || p.week }} {{ p.shift || '' }} {{ p.qualification || '' }}
            — 필요 {{ p.need ?? p.need_minutes }} / 가용 {{ p.available ?? p.capacity_minutes }}
          </li>
        </ul>
      </div>
      <div>
        <b class="small">충돌 집합 ({{ result.diagnosis.conflict.status }})</b>
        <span v-if="result.diagnosis.conflict.status === 'CONFLICT_FOUND'" class="small"
              :class="result.diagnosis.conflict.subset_minimal ? 'ok' : 'warn'">
          {{ result.diagnosis.conflict.subset_minimal ? '포함관계 최소 (검증됨)' : '최소성 미검증' }}
        </span>
        <ul class="plain small">
          <li v-for="g in result.diagnosis.conflict.groups" :key="g.name">
            <code>{{ g.name }}</code>
            <span class="muted"> {{ g.necessary_verified === true ? '필요 검증' : g.necessary_verified === null ? '보류(UNKNOWN)' : '' }}</span>
          </li>
        </ul>
      </div>
      <div v-if="result.diagnosis.shortage.shortage">
        <b class="small">최소 부족량 Σu = {{ result.diagnosis.shortage.total_shortage }}</b>
        <span class="small muted"> (하한 {{ result.diagnosis.shortage.lower_bound }})</span>
        <ul class="plain small">
          <li v-for="(u, k) in result.diagnosis.shortage.shortage" :key="k"><code>{{ k }}</code>: {{ u }}명</li>
        </ul>
      </div>
      <p v-else class="small muted">{{ result.diagnosis.shortage.note }}</p>
    </div>
  </div>
</template>

<style scoped>
.metric { display: inline-flex; flex-direction: column; min-width: 90px; padding: .3rem .6rem; border: 1px solid var(--line); border-radius: 6px; }
.metric b { font-size: 1.1rem; }
.diag { margin-top: .8rem; padding: .6rem; border: 1px dashed var(--bad); border-radius: 6px; }
</style>
