<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { useWork } from '../work'
import Feedback from '../components/Feedback.vue'

const route = useRoute()
const { busy, error, note, run, write, base } = useWork()
const law = computed(() => route.path === '/rules/law')
const catalog = ref(null)
const lawRules = ref([])
const companyRules = ref([])
const employees = ref([])
const shifts = ref([])
const sources = ref(null)
const drafts = ref({})
const weekdays = ['월', '화', '수', '목', '금', '토', '일']
const verdicts = { consistent: '일치', inconsistent: '불일치', unclear: '판단 불가' }

const lawByType = computed(() => Object.fromEntries(lawRules.value.map((r) => [r.rule_type, r])))
const companyByType = computed(() =>
  Object.fromEntries(companyRules.value.filter((r) => !r.law_version_id).map((r) => [r.rule_type, r])),
)
const kinds = computed(() =>
  (catalog.value?.hard || []).filter((k) => (law.value ? k.law : k.editable)),
)
const fixedKinds = computed(() => (catalog.value?.hard || []).filter((k) => !k.editable))
const shownParams = (kind) =>
  kind.params.filter((p) => p.type !== 'fixed' && (!law.value || kind.law_params.includes(p.name)))

function reset() {
  const next = {}
  for (const kind of kinds.value) {
    const saved = law.value ? lawByType.value[kind.rule_type] : companyByType.value[kind.rule_type]
    const parameters = {}
    for (const p of shownParams(kind)) {
      const value = saved?.parameters?.[p.name]
      parameters[p.name] = p.type === 'map' ? { ...(value || {}) } : value ?? ''
    }
    next[kind.rule_type] = {
      parameters,
      reference: saved?.reference || '',
      note: saved?.note || '',
    }
  }
  drafts.value = next
}

async function load() {
  const [c, l, p] = await Promise.all([
    api.get(base + 'rule-catalog/'),
    api.get(base + 'law-rules/'),
    api.get(base + 'policy-rules/'),
  ])
  catalog.value = c.data
  lawRules.value = l.data
  companyRules.value = p.data.rules
  employees.value = p.data.employees
  shifts.value = p.data.shifts
  reset()
}
onMounted(() => run(load))
watch(law, () => run(load))

function payload(kind) {
  const draft = drafts.value[kind.rule_type]
  const parameters = {}
  for (const p of shownParams(kind)) {
    const value = draft.parameters[p.name]
    if (p.type === 'int') {
      if (value === '' || value === null) throw Error(p.label + ' 값을 입력하세요.')
      parameters[p.name] = Number(value)
    } else {
      parameters[p.name] = Object.fromEntries(
        Object.entries(value).filter(([, v]) => v !== '' && v !== null && v !== undefined),
      )
    }
  }
  if (!law.value)
    for (const p of kind.params) if (p.type === 'fixed') parameters[p.name] = p.fixed
  return parameters
}

function save(kind) {
  run(async () => {
    const parameters = payload(kind)
    if (law.value) {
      if (!confirm(kind.label + ' 법령 값을 저장할까요? 모든 사업장에 적용되며, 기존 초안은 다시 계산해야 합니다.')) return
      const draft = drafts.value[kind.rule_type]
      await write('law-rules/' + kind.rule_type + '/', { parameters, reference: draft.reference, note: draft.note }, 'put')
    } else {
      await write('policy-rules/' + kind.rule_type + '/', { parameters }, 'put')
    }
    await load()
  }, '저장했습니다. 다음 계산부터 적용됩니다.')
}

function remove(kind) {
  const scope = law.value ? '법령 규칙(모든 사업장)' : '사내 규정 규칙'
  if (!confirm(kind.label + ' ' + scope + '을 삭제할까요?')) return
  run(async () => {
    await write((law.value ? 'law-rules/' : 'policy-rules/') + kind.rule_type + '/', {}, 'delete')
    await load()
  }, '삭제했습니다.')
}

function loadSources() {
  run(async () => {
    sources.value = (await api.get(base + 'law-rules/sources/')).data
  })
}
function evaluate() {
  run(async () => {
    lawRules.value = (await api.post(base + 'law-rules/evaluation/', {}, { timeout: 110000 })).data
  }, 'GMS 평가를 받았습니다. 평가는 참고용이며 계산에 영향을 주지 않습니다.')
}
const articlesFor = (kind) =>
  (sources.value || []).filter((a) =>
    kind.law_articles.some((r) => r.law_id === a.law_id && r.number === a.number),
  )

// 사내 규정이 법령보다 느슨하면 법령 값이 적용된다는 점을 알린다.
// 라벨이 단위만(분·일·명)이거나 "(분)"으로 끝나면 단위를 입력칸 오른쪽에 붙인다.
function paramUnit(p) {
  return p.label.length <= 1 ? p.label : p.label.match(/\((.+)\)$/)?.[1] || ''
}
function paramName(p) {
  return p.label.length <= 1 ? '기준값' : p.label.replace(/\s*\(.+\)$/, '')
}
function lawNotice(kind) {
  const saved = lawByType.value[kind.rule_type]
  if (!saved) return ''
  const values = Object.entries(saved.parameters).map(([k, v]) => {
    const p = kind.params.find((x) => x.name === k)
    // 라벨이 단위만이면(분·일·명) 값 뒤에 붙인다.
    return p?.label && p.label.length <= 1 ? v + p.label : (p?.label || k) + ' ' + v
  })
  return '법령: ' + values.join(', ')
}
function looser(kind) {
  const saved = lawByType.value[kind.rule_type]
  if (!saved || !kind.stricter) return false
  const [name] = kind.law_params
  const mine = Number(drafts.value[kind.rule_type]?.parameters[name])
  if (Number.isNaN(mine) || drafts.value[kind.rule_type]?.parameters[name] === '') return false
  return kind.stricter === 'upper' ? mine > saved.parameters[name] : mine < saved.parameters[name]
}
</script>

<template>
  <div class="stack">
    <Feedback :busy :error :note />
    <section class="card stack">
      <h2>{{ law ? '법령 규칙' : '사내 규정 규칙' }}</h2>
      <p v-if="law" class="muted">
        모든 사업장에 일괄 적용됩니다. 값을 저장하면 모든 사업장의 기존 초안은 다시 계산해야 합니다.
        사내 규정에 같은 항목이 있으면 둘 중 엄격한 값이 적용됩니다.
      </p>
      <p v-else class="muted">
        이 사업장에만 적용됩니다. 법령 규칙과 같은 항목은 둘 중 엄격한 값이 적용되므로 법령보다 느슨하게
        정할 수 없습니다.
      </p>
      <div v-if="law" class="row">
        <button class="secondary" :disabled="busy" @click="loadSources">관련 법령 조회</button>
        <button class="secondary" :disabled="busy || !lawRules.length" @click="evaluate">GMS 평가 요청</button>
      </div>
    </section>

    <article class="card stack" v-for="kind in kinds" :key="kind.rule_type">
      <div class="row">
        <h3>{{ kind.label }}</h3>
        <span v-if="law ? lawByType[kind.rule_type] : companyByType[kind.rule_type]" class="badge">적용 중</span>
        <span v-else class="badge">미등록</span>
      </div>

      <template v-if="drafts[kind.rule_type]">
        <div class="grid">
          <template v-for="p in shownParams(kind)" :key="p.name">
            <label v-if="p.type === 'int'"
              >{{ paramName(p) }}
              <span class="unit-field">
                <input type="number" :min="p.min ?? undefined" :max="p.max ?? undefined" step="1"
                  v-model="drafts[kind.rule_type].parameters[p.name]" />
                <span v-if="paramUnit(p)">{{ paramUnit(p) }}</span>
              </span>
            </label>
          </template>
          <template v-if="law">
            <label>근거 법령<input maxlength="200" v-model="drafts[kind.rule_type].reference" placeholder="예: 근로기준법 제50조" /></label>
            <label>메모<input maxlength="500" v-model="drafts[kind.rule_type].note" /></label>
          </template>
        </div>

        <template v-for="p in shownParams(kind)" :key="'map-' + p.name">
          <details v-if="p.type === 'map'">
            <summary>{{ p.label }}</summary>
            <div class="grid">
              <template v-if="p.map === 'employee'">
                <label v-for="e in employees" :key="e.id"
                  >{{ e.name }}
                  <select v-model="drafts[kind.rule_type].parameters[p.name][String(e.id)]">
                    <option :value="undefined">지정 안 함</option>
                    <option v-for="(d, i) in weekdays" :key="i" :value="i">{{ d }}</option>
                  </select>
                </label>
              </template>
              <template v-else>
                <label v-for="sh in shifts" :key="sh.id"
                  >{{ sh.code }}
                  <input maxlength="20" v-model="drafts[kind.rule_type].parameters[p.name][String(sh.id)]" placeholder="근무군 이름" />
                </label>
              </template>
            </div>
          </details>
        </template>
      </template>

      <p v-if="!law && lawNotice(kind)" class="muted">{{ lawNotice(kind) }}</p>
      <p v-if="!law && looser(kind)" class="warn">법령보다 느슨한 값입니다. 계산에는 법령 값이 적용됩니다.</p>

      <template v-if="law && lawByType[kind.rule_type]">
        <p class="muted">
          최종 수정 · {{ lawByType[kind.rule_type].updated_by || '초기 자료' }} ·
          {{ String(lawByType[kind.rule_type].updated_at).slice(0, 16).replace('T', ' ') }}
        </p>
        <div v-if="lawByType[kind.rule_type].evaluation.verdict" class="stack">
          <p :class="lawByType[kind.rule_type].evaluation.verdict === 'consistent' ? 'muted' : 'warn'">
            GMS 평가 · {{ verdicts[lawByType[kind.rule_type].evaluation.verdict] }}
            <span v-if="!lawByType[kind.rule_type].evaluation_current">(값 변경 전 평가)</span>
            · {{ lawByType[kind.rule_type].evaluation.reason }}
          </p>
          <blockquote v-if="lawByType[kind.rule_type].evaluation.quote">
            {{ lawByType[kind.rule_type].evaluation.quote }}
          </blockquote>
        </div>
        <p v-else class="muted">GMS 평가 전입니다.</p>
      </template>

      <details v-if="law && sources">
        <summary>관련 조문</summary>
        <p v-if="!articlesFor(kind).length" class="muted">조회된 조문이 없습니다.</p>
        <div v-for="a in articlesFor(kind)" :key="a.law_id + a.number" class="stack">
          <strong>{{ a.law_name }} 제{{ a.number }}조 · 시행 {{ a.effective_date }}</strong>
          <pre class="law-text">{{ a.content }}</pre>
          <a :href="a.source_url" target="_blank" rel="noopener noreferrer">법제처 원문</a>
        </div>
      </details>

      <div class="row">
        <button :disabled="busy" @click="save(kind)">저장</button>
        <button
          v-if="law ? lawByType[kind.rule_type] : companyByType[kind.rule_type]"
          class="danger" :disabled="busy" @click="remove(kind)">
          삭제
        </button>
      </div>
    </article>

    <section v-if="!law && catalog" class="card stack">
      <h3>항상 적용되는 조건</h3>
      <p class="muted">값을 입력하지 않으며 다른 등록 정보로 계산에 반영됩니다.</p>
      <div class="row">
        <span class="badge" v-for="k in fixedKinds" :key="k.rule_type">{{ k.label }}</span>
        <span class="badge" v-for="k in catalog.soft" :key="k.rule_type">{{ k.label }} · 선택</span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.unit-field { display: flex; align-items: center; gap: 8px; }
.unit-field input { width: 9rem; max-width: 100%; }
.unit-field span { color: var(--muted); font-weight: 600; }
.law-text {
  white-space: pre-wrap;
  max-height: 16rem;
  overflow: auto;
}
blockquote {
  margin: 0;
  padding-left: 0.75rem;
  border-left: 3px solid currentColor;
  opacity: 0.8;
}
</style>
