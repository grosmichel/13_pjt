<script setup>
import { computed, ref } from 'vue'
import { api } from '../api'
import ScheduleGrid from './ScheduleGrid.vue'

const emit = defineEmits(['created'])

const gen = ref({ seed: 7, n_emp: 5, n_days: 7, n_shifts: 2, start: '2026-12-14' })
const text = ref('')
const mode = ref('GENERATE')
const solver = ref('cpsat')
const alternatives = ref(0)
const title = ref('')
const busy = ref(false)
const error = ref('')
const check = ref(null)
const scenarios = ref([])
const scenario = ref(null)          // 선택된 인수 테스트 시나리오

const parsed = computed(() => {
  try { return text.value ? JSON.parse(text.value) : null } catch { return undefined }
})

// initial=true: 첫 진입 시 기본값. 응답 전에 사용자가 입력(시나리오 등)을 채웠으면 덮어쓰지 않는다.
async function loadSample(initial = false) {
  error.value = ''
  const q = new URLSearchParams(gen.value).toString()
  const r = await api.get(`/sample/?${q}`)
  if (initial && text.value) return
  text.value = JSON.stringify(r.instance, null, 2)
  check.value = null
}

async function loadScenarios() {
  scenarios.value = await api.get('/scenarios/')
}

function pickScenario(sc) {
  scenario.value = sc
  text.value = JSON.stringify(sc.instance, null, 2)
  mode.value = sc.mode
  solver.value = 'cpsat'
  alternatives.value = sc.mode === 'REPAIR' ? 2 : 0
  title.value = `사례 ${sc.key} ${sc.title}`
  check.value = null
}

async function onFile(ev) {
  const f = ev.target.files[0]
  if (f) text.value = await f.text()
}

async function validate() {
  error.value = ''
  try { check.value = await api.post('/validate/', { instance: parsed.value }) } catch (e) { error.value = e.message }
}

async function run() {
  if (!parsed.value) { error.value = 'JSON 형식 오류'; return }
  busy.value = true
  error.value = ''
  try {
    const v = await api.post('/schedules/', {
      instance: parsed.value, mode: mode.value, solver: solver.value,
      alternatives: alternatives.value, title: title.value,
    })
    emit('created', v.id)
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

loadSample(true)
loadScenarios()
</script>

<template>
  <div class="grid2">
    <section class="panel">
      <h2>1. 입력</h2>
      <div class="scen">
        <b class="small">기획서 인수 테스트 시나리오</b>
        <div class="row" style="margin-top: .3rem">
          <button
            v-for="sc in scenarios" :key="sc.key"
            :class="{ on: scenario?.key === sc.key }"
            :title="sc.title"
            @click="pickScenario(sc)"
          >{{ sc.key }}</button>
        </div>
        <p v-if="scenario" class="small" style="margin: .4rem 0 0">
          <b>{{ scenario.key }}. {{ scenario.title }}</b> ({{ scenario.mode }})<br />
          <span class="muted">기대: {{ scenario.expected }}</span>
        </p>
      </div>
      <div class="row small">
        <b>합성 데이터</b>
        <label class="inline">seed <input v-model.number="gen.seed" type="number" style="width: 70px" /></label>
        <label class="inline">직원 <input v-model.number="gen.n_emp" type="number" min="1" style="width: 55px" /></label>
        <label class="inline">일수 <input v-model.number="gen.n_days" type="number" min="1" style="width: 55px" /></label>
        <label class="inline">교대
          <select v-model.number="gen.n_shifts"><option :value="1">1</option><option :value="2">2</option><option :value="3">3</option></select>
        </label>
        <label class="inline">시작 <input v-model="gen.start" type="date" /></label>
        <button @click="loadSample(); scenario = null">불러오기</button>
      </div>
      <div class="row small" style="margin: .4rem 0">
        <span>또는 JSON 파일</span><input type="file" accept=".json" @change="onFile" />
      </div>
      <textarea v-model="text" rows="22" spellcheck="false"></textarea>
      <p v-if="parsed === undefined" class="error small">JSON 파싱 오류</p>
      <div class="row">
        <button :disabled="!parsed" @click="validate">입력 검증 · 사전진단</button>
      </div>
      <div v-if="check" class="small" style="margin-top: .5rem">
        <p :class="check.input_errors.length ? 'error' : 'ok'">
          입력 오류 {{ check.input_errors.length }}건 · rev {{ check.input_revision }}
        </p>
        <ul class="plain error"><li v-for="e in check.input_errors" :key="e">{{ e }}</li></ul>
        <ul class="plain warn"><li v-for="b in check.confirmation_blockers" :key="b">{{ b }}</li></ul>
        <p v-if="!check.pre_diagnosis.length && !check.input_errors.length" class="muted">
          사전진단(필요조건) 위반 없음 — 가능하다는 보장은 아님
        </p>
        <ul class="plain error">
          <li v-for="(p, i) in check.pre_diagnosis" :key="i">{{ p }}</li>
        </ul>
      </div>
    </section>

    <section class="panel">
      <h2>2. 생성</h2>
      <div class="row">
        <label class="inline">모드
          <select v-model="mode">
            <option value="GENERATE">GENERATE — lexmin(D,P,F,O)</option>
            <option value="GENERATE_ROBUST">GENERATE_ROBUST — lexmin(D,P,F,R,O)</option>
            <option value="LEAVE_CHECK">LEAVE_CHECK — lexmin(D,C,W,P,F,O)</option>
            <option value="REPAIR">REPAIR — lexmin(C,W,D,P,F,O)</option>
          </select>
        </label>
        <label class="inline">솔버
          <select v-model="solver">
            <option value="cpsat">CP-SAT</option>
            <option value="greedy">Greedy (비교 기준)</option>
            <option value="exhaustive">완전탐색 (소규모)</option>
          </select>
        </label>
        <label class="inline">대안
          <select v-model.number="alternatives" :disabled="solver !== 'cpsat'">
            <option :value="0">0</option><option :value="1">1</option><option :value="2">2</option>
          </select>
        </label>
      </div>
      <div class="row" style="margin-top: .5rem">
        <input v-model="title" placeholder="버전 이름 (선택)" style="flex: 1" />
        <button class="primary" :disabled="busy || !parsed" @click="run">{{ busy ? '계산 중…' : '근무표 생성' }}</button>
      </div>
      <p class="small muted">
        시간 예산은 입력의 params.time_limit_ms (단계 공유). 기준 근무표(baseline)가 없으면 C·W는 미적용.
      </p>
      <p v-if="error" class="error">{{ error }}</p>
      <h3 style="margin-top: 1rem">입력 미리보기</h3>
      <ScheduleGrid v-if="parsed" :instance="parsed" />
    </section>
  </div>
</template>

<style scoped>
.scen { border: 1px solid var(--line); border-radius: 6px; padding: .5rem .6rem; margin-bottom: .7rem; background: #fafbff; }
.scen button.on { background: var(--accent); border-color: var(--accent); color: #fff; }
</style>
