<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, explain, list } from '../api'
import Feedback from '../components/Feedback.vue'
import CaseWorkspace from '../components/CaseWorkspace.vue'
const workspace = ref(null)
const saved = ref([])
function exportReferences() {
  const content = saved.value.map(({ id, working_minutes }) => ({
    scenario_id: id,
    working_minutes,
  }))
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' }),
  )
  const a = document.createElement('a')
  a.href = url
  a.download = 'shiftplanner-references.json'
  a.click()
  URL.revokeObjectURL(url)
}
async function importReferences(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value) return
  if (!confirm('현재 비교 목록을 백업 파일의 목록으로 교체할까요?')) return
  busy.value = true
  error.value = ''
  try {
    if (file.size > 16384) throw Error('백업 파일 크기가 너무 큽니다.')
    const content = JSON.parse(await file.text())
    saved.value = (await api.put('datasets/references/', { items: content })).data
  } catch (e) {
    error.value = e instanceof SyntaxError ? '백업 파일의 JSON 형식을 확인하세요.' : explain(e)
  } finally {
    busy.value = false
  }
}
async function bookmark(scenario_id, remove = false) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    saved.value = (
      await api({
        method: remove ? 'delete' : 'post',
        url: 'datasets/references/',
        data: { scenario_id, working_minutes: target.value },
      })
    ).data
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
const id = useRoute().params.id,
  sources = ref([]),
  selected = ref(null),
  detail = ref(null)
const rows = ref([]),
  busy = ref(false),
  error = ref(''),
  target = ref(420),
  job = ref(''),
  q = ref('')
const page = ref(1),
  next = ref(false),
  count = ref(0),
  note = ref('')
const ds = computed(() => sources.value.find((x) => x.id === selected.value))
const cms = computed(() => ds.value?.title.startsWith('CMS PBJ'))
const labels = {
  actual_daily_work_hours: '실제 일별 근로시간',
  actual_reported_interval: '실제 설문 구간',
  external_synthetic: '합성 실험',
  actual_calendar: '실제 근태 달력',
  actual_aggregate: '실제 집계',
}
function useCopy(c) {
  const source = sources.value.find(
    (item) => item.title === c.title && item.version === c.source_version,
  )
  if (!source) {
    error.value = '저장 당시의 데이터 버전이 없습니다.'
    return
  }
  target.value = c.working_minutes
  selected.value = source.id
  job.value = q.value = ''
  search(true)
}
function changeSource() {
  job.value = q.value = ''
  return search()
}
async function search(recommend = false, n = 1) {
  if (busy.value) return
  busy.value = true
  error.value = note.value = ''
  rows.value = []
  try {
    if (!sources.value.length) {
      saved.value = (await api.get('datasets/references/')).data
      sources.value = (await list('datasets/')).filter((x) => x.count)
      if (!sources.value.length) return
      if (id) detail.value = (await api.get('datasets/scenarios/' + id + '/')).data
      selected.value = detail.value?.dataset_id || sources.value[0].id
      if (id) return
    }
    const params = recommend
      ? { dataset_id: selected.value, working_minutes: target.value }
      : { q: q.value, page: n }
    if (cms.value && job.value) params.job_code = job.value
    const { data } = await api.get(
      recommend ? 'datasets/recommendations/' : 'datasets/' + selected.value + '/scenarios/',
      { params },
    )
    rows.value = data.results
    count.value = data.count
    next.value = !!data.next
    page.value = n
    note.value = data.limitations || ''
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
onMounted(() => search())
</script>
<template>
  <div class="stack">
    <Feedback :busy :error />
    <CaseWorkspace v-if="!id" ref="workspace" :saving="busy" @use="useCopy" />
    <details class="card references" open>
      <summary>내 비교 목록 · {{ saved.length }}건 (세션 저장)</summary>
      <p class="muted">
        참조 ID와 목표 근로분만 파일에 저장하여 다시 불러올 수 있습니다. 로그아웃 후에도 보관하려면
        개인 작업공간에 복사하세요.
      </p>
      <div class="row">
        <button class="secondary" :disabled="busy || !saved.length" @click="exportReferences">
          비교 목록 백업
        </button>
        <label
          >백업 복원<input
            type="file"
            accept="application/json,.json"
            :disabled="busy"
            @change="importReferences"
        /></label>
      </div>
      <div class="row saved-item" v-for="item in saved" :key="item.id">
        <router-link :to="'/datasets/scenarios/' + item.id">{{ item.source_key }}</router-link>
        <span>목표 {{ item.working_minutes }}분</span>
        <span v-if="item.original_data.work_hours != null"
          >기록 {{ item.original_data.work_hours }}시간</span
        >
        <button
          v-if="!id"
          class="secondary"
          :disabled="busy"
          @click="workspace.copy(item.id, item.working_minutes)"
        >
          비교 조건 복사</button
        ><button class="secondary" :disabled="busy" @click="bookmark(item.id, true)">제외</button>
      </div>
    </details>
    <p v-if="!sources.length && !busy" class="card">
      사례가 없습니다. 관리자가 v4 데이터를 적재한 뒤 사용할 수 있습니다.
    </p>
    <section v-if="ds" class="card stack">
      <router-link v-if="id" to="/datasets">← 사례 목록</router-link>
      <div class="row">
        <h2 v-if="id">{{ ds.title }} · {{ detail.source_key }}</h2>
        <select
          v-else
          aria-label="자료 선택"
          :disabled="busy"
          v-model="selected"
          @change="changeSource"
        >
          <option v-for="d in sources" :key="d.id" :value="d.id">
            {{ d.title }} · {{ d.count }}건
          </option>
        </select>
        <a :href="ds.source_url" target="_blank" rel="noopener noreferrer">원본 출처 ↗</a>
        <span class="badge">{{ ds.license }}</span>
      </div>
      <p class="muted">교육팀 내부용입니다. 원본 이용조건을 확인하기 전에는 재배포하지 마세요.</p>
      <template v-if="detail">
        <p v-if="detail.original_data.classification || detail.original_data.work_hours != null" class="row">
          <strong v-if="detail.original_data.classification">{{ labels[detail.original_data.classification] || detail.original_data.classification }}</strong>
          <span v-if="detail.original_data.work_hours != null">기록된 근로시간 {{ detail.original_data.work_hours }}시간</span>
        </p>
        <details>
          <summary>원본 항목 보기</summary>
          <div class="scroll">
            <table>
              <tbody>
                <tr v-for="(v, k) in detail.original_data" :key="k">
                  <th>{{ k }}</th>
                  <td>{{ k === 'classification' ? labels[v] || v : v }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </template>
      <template v-else>
        <form v-if="cms" class="row recommend" @submit.prevent="search(true)">
          <label
            >하루 목표 근로분<input
              v-model.number="target"
              required
              type="number"
              min="1"
              max="1440"
          /></label>
          <label>직종 코드<input v-model.trim="job" pattern="[0-9]+" placeholder="전체" /></label>
          <button :disabled="busy">가까운 사례 5건 추천</button>
        </form>
        <p v-if="cms" class="muted">
          하루 총 근로분과 목표의 차이가 작은 순서입니다. 24시간 초과 기록은 제외합니다.
        </p>
        <form class="row" @submit.prevent="search()">
          <input v-model.trim="q" aria-label="사례 번호" placeholder="사례 번호 검색" /><button
            :disabled="busy"
            class="secondary"
          >
            목록 조회
          </button>
        </form>
        <p v-if="note">{{ note }}</p>
        <p class="muted" v-if="!busy && !error">
          {{
            rows.length
              ? (note ? '추천 후보 ' : '조회 결과 ') + count + '건'
              : '조건에 맞는 사례가 없습니다.'
          }}
        </p>
        <div v-if="rows.length" class="scroll">
          <table>
            <thead>
              <tr>
                <th>사례 번호</th>
                <th>분류</th>
                <th>국가</th>
                <th v-if="cms">근로시간 · 직종</th>
                <th v-if="note">추천 이유</th>
                <th>저장</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id">
                <td>
                  <router-link :to="'/datasets/scenarios/' + r.id">{{ r.source_key }}</router-link>
                </td>
                <td>{{ labels[r.original_data.classification] }}</td>
                <td>{{ r.country }}</td>
                <td v-if="cms">
                  {{ r.original_data.work_hours }}시간 · {{ r.original_data.job_codes }}
                </td>
                <td v-if="note">{{ r.reason }}</td>
                <td>
                  <div class="row">
                    <button v-if="cms" class="secondary" :disabled="busy" @click="bookmark(r.id)">
                      목록에 담기
                    </button>
                    <button :disabled="busy" @click="workspace.copy(r.id, target)">
                      개인 복사
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="!note && (page > 1 || next)" class="row">
          <button class="secondary" :disabled="busy || page === 1" @click="search(false, page - 1)">
            이전</button
          >{{ page }}쪽<button
            class="secondary"
            :disabled="busy || !next"
            @click="search(false, page + 1)"
          >
            다음
          </button>
        </div>
      </template>
    </section>
  </div>
</template>
<style scoped>
.references .row {
  margin-top: 14px;
  align-items: flex-end;
}
.references .saved-item {
  align-items: center;
  border-top: 1px solid var(--line);
  padding-top: 14px;
}
.saved-item a {
  margin-right: auto;
}
input::file-selector-button {
  cursor: pointer;
  color: var(--blue-ink);
  background: var(--blue-soft);
  border-radius: 6px;
  border: 0;
  padding: 5px 10px;
  margin-right: 12px;
}
.recommend {
  background: var(--raised);
  padding: 18px;
  border-radius: 12px;
  align-items: flex-end;
}
select,
input {
  max-width: 100%;
}
</style>
