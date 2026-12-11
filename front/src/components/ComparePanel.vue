<script setup>
import { ref } from 'vue'
import { api, OBJ_LABELS, STATUS_LABELS } from '../api'

// P0 필수 비교: 동일 입력·동일 검사기로 CP-SAT / Greedy / 완전탐색(소규모)
const cfg = ref({ seedFrom: 1, seedTo: 10, n_emp: 4, n_days: 4, n_shifts: 2, mode: 'GENERATE' })
const rows = ref([])
const busy = ref(false)
const error = ref('')
const SOLVERS = ['cpsat', 'greedy', 'exhaustive']
const KEYS = ['D', 'P', 'F', 'O']

async function run() {
  busy.value = true
  error.value = ''
  rows.value = []
  try {
    for (let seed = cfg.value.seedFrom; seed <= cfg.value.seedTo; seed++) {
      const { n_emp, n_days, n_shifts, mode } = cfg.value
      const { instance } = await api.get(`/sample/?seed=${seed}&n_emp=${n_emp}&n_days=${n_days}&n_shifts=${n_shifts}`)
      instance.params.time_limit_ms = 10000
      const r = await api.post('/compare/', { instance, mode })
      rows.value.push({ seed, ...r })
    }
  } catch (e) { error.value = e.message } finally { busy.value = false }
}

function summary(solver) {
  const rs = rows.value.map((r) => r[solver]).filter((r) => r && !r.skipped)
  const ok = rs.filter((r) => r.validation_passed)
  const avg = (k) => ok.length ? (ok.reduce((a, r) => a + r.solution_metrics[k], 0) / ok.length).toFixed(2) : '—'
  return {
    n: rs.length, ok: ok.length,
    ms: rs.length ? (rs.reduce((a, r) => a + r.runtime_ms, 0) / rs.length).toFixed(0) : '—',
    ...Object.fromEntries(KEYS.map((k) => [k, avg(k)])),
  }
}

function download() {
  const header = ['seed', 'solver', 'status', 'validation_passed', 'runtime_ms', ...KEYS]
  const lines = [header.join(',')]
  for (const r of rows.value) {
    for (const s of SOLVERS) {
      const x = r[s]
      if (!x || x.skipped) continue
      lines.push([r.seed, s, x.status, x.validation_passed, x.runtime_ms,
        ...KEYS.map((k) => x.solution_metrics?.[k] ?? '')].join(','))
    }
  }
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/csv' }))
  a.download = `compare_${cfg.value.mode}_${cfg.value.seedFrom}-${cfg.value.seedTo}.csv`
  a.click()
}
</script>

<template>
  <section class="panel">
    <h2>비교 실험 — CP-SAT vs Greedy vs 완전탐색</h2>
    <p class="small muted">합성 데이터(data_source=synthetic). 실패 사례도 표에 그대로 남기며 평균은 검증 통과 사례만으로 계산합니다.</p>
    <div class="row">
      <label class="inline">seed <input v-model.number="cfg.seedFrom" type="number" style="width: 60px" /> ~
        <input v-model.number="cfg.seedTo" type="number" style="width: 60px" /></label>
      <label class="inline">직원 <input v-model.number="cfg.n_emp" type="number" style="width: 55px" /></label>
      <label class="inline">일수 <input v-model.number="cfg.n_days" type="number" style="width: 55px" /></label>
      <label class="inline">교대 <input v-model.number="cfg.n_shifts" type="number" min="1" max="3" style="width: 55px" /></label>
      <label class="inline">모드
        <select v-model="cfg.mode"><option>GENERATE</option><option>GENERATE_ROBUST</option></select>
      </label>
      <button class="primary" :disabled="busy" @click="run">{{ busy ? `실행 중… (${rows.length})` : '실행' }}</button>
      <button :disabled="!rows.length" @click="download">CSV</button>
    </div>
    <p v-if="error" class="error">{{ error }}</p>

    <template v-if="rows.length">
      <h3 style="margin-top: 1rem">요약</h3>
      <table>
        <thead><tr><th>솔버</th><th>성공/전체</th><th>평균 ms</th><th v-for="k in KEYS" :key="k">{{ k }} {{ OBJ_LABELS[k] }}</th></tr></thead>
        <tbody>
          <tr v-for="s in SOLVERS" :key="s">
            <td>{{ s }}</td>
            <td>{{ summary(s).ok }} / {{ summary(s).n }}</td>
            <td>{{ summary(s).ms }}</td>
            <td v-for="k in KEYS" :key="k">{{ summary(s)[k] }}</td>
          </tr>
        </tbody>
      </table>

      <h3 style="margin-top: 1rem">사례별</h3>
      <table>
        <thead><tr><th>seed</th><th v-for="s in SOLVERS" :key="s">{{ s }} (상태 · D/P/F/O · ms)</th></tr></thead>
        <tbody>
          <tr v-for="r in rows" :key="r.seed">
            <td>{{ r.seed }}</td>
            <td v-for="s in SOLVERS" :key="s" class="small">
              <template v-if="r[s]?.skipped"><span class="muted">생략 (조합 과다)</span></template>
              <template v-else>
                <span class="badge" :class="r[s].status">{{ STATUS_LABELS[r[s].status] || r[s].status }}</span>
                <span v-if="r[s].solution_metrics"> {{ KEYS.map((k) => r[s].solution_metrics[k]).join('/') }}</span>
                <span class="muted"> · {{ r[s].runtime_ms }}</span>
              </template>
            </td>
          </tr>
        </tbody>
      </table>
    </template>
  </section>
</template>
