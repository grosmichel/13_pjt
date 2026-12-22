<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { api } from '../api'
import { useWork } from '../work'
import Feedback from '../components/Feedback.vue'
import { skillName } from '../records'

const { base, store, run, busy, error, note } = useWork()
const inventory = ref(null)
const source = ref('')
const filename = ref('')
const preview = ref(null)
let active = true
onBeforeUnmount(() => { active = false })
const sections = [
  ['employees', '직원', '/employees'],
  ['shifts', '교대 유형', '/settings/shifts'],
  ['demands', '인력 수요', '/settings/demands'],
  ['schedules', '근무표 기간', '/schedules'],
  ['leaves', '휴가 신청', '/leaves'],
]
const exports = [
  ['employees', '직원'],
  ['contracts', '근로계약'],
  ['schedules', '근무표 배정 및 버전'],
  ['leaves', '휴가 현황'],
  ['adjustments', '조율 대안'],
]

async function load() {
  inventory.value = (await api.get(base + 'data/')).data
}
onMounted(() => run(load))
onBeforeRouteLeave(() =>
  !store.user || !source.value || window.confirm('등록하지 않은 직원 파일을 닫을까요?'),
)

function clear() {
  source.value = filename.value = ''
  preview.value = null
}

function selectFile(file) {
  if (!file || busy.value) return
  clear()
  run(async () => {
    if (!/\.csv$/i.test(file.name) || file.size > 250000)
      throw Error('250 KB 이하의 UTF-8 CSV 파일을 선택하세요.')
    source.value = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
    filename.value = file.name
    preview.value = (await api.post(base + 'data/employees/preview/', { csv: source.value })).data
  })
}

function fileSelected(event) {
  selectFile(event.target.files[0])
  event.target.value = ''
}

function save() {
  if (!preview.value) return
  const count = preview.value.rows.length
  run(async () => {
    const { data } = await api.post(base + 'data/employees/import/', {
      csv: source.value,
      expected_revision: preview.value.revision,
    })
    clear()
    try {
      const site = (await api.get(base)).data
      if (!active || store.workplace?.id !== site.id) return
      if (site.revision >= store.workplace.revision)
        store.choose(site)
      await load()
    } catch {
      throw Error(data.created + '명을 등록했습니다. 화면을 새로고침해 반영 내용을 확인하세요.')
    }
  }, count + '명을 등록했습니다.')
}

function download(kind) {
  run(async () => {
    const { data } = await api.get(base + 'data/export/' + kind + '/', { responseType: 'text' })
    const url = URL.createObjectURL(new Blob([data], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = kind + '.csv'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  })
}
</script>

<template>
  <div class="stack">
    <Feedback :busy :error :note />
    <section v-if="inventory" class="card stack">
      <div class="row">
        <h2>{{ store.workplace.name }}</h2>
        <span class="muted">변경 번호 {{ inventory.revision }}</span>
      </div>
      <p class="muted">현재 사업장 데이터베이스의 집계입니다. 근무 사례 출처는 <router-link to="/datasets">근무 사례 추천</router-link>에서 확인할 수 있습니다.</p>
      <div class="inventory">
        <router-link v-for="[key, label, path] in sections" :key="key" :to="path">
          {{ label }} <strong>{{ inventory[key] }}건</strong>
        </router-link>
      </div>
      <p v-if="inventory.latest_leave_created_at">마지막 휴가 신청 {{ new Date(inventory.latest_leave_created_at).toLocaleString('ko-KR') }}</p>
      <p v-if="!inventory.active_employees || !inventory.shifts || !inventory.demands || inventory.missing_current_contract" class="warn">
        초기 설정 확인<span v-if="!inventory.active_employees"> · 활성 직원 등록</span><span v-if="!inventory.shifts"> · 교대 유형 등록</span><span v-if="!inventory.demands"> · 인력 수요 등록</span><span v-if="inventory.missing_current_contract"> · 현재 유효 계약이 없는 직원 {{ inventory.missing_current_contract }}명</span>
      </p>
    </section>
    <section class="card stack" @dragover.prevent @drop.prevent="selectFile($event.dataTransfer.files[0])">
      <h2>직원 일괄 등록</h2>
      <p class="muted">UTF-8 CSV를 선택하거나 여기에 놓으세요. 최대 500행이며 사번, 이름, 자격을 받습니다. 자격은 | 문자로 구분합니다.</p>
      <div class="row">
        <label>직원 CSV<input type="file" accept=".csv,text/csv" :disabled="busy" @change="fileSelected" /></label>
        <button class="secondary" :disabled="busy" @click="download('employee-template')">등록 양식 다운로드</button>
      </div>
      <p v-if="filename">{{ filename }}</p>
      <template v-if="preview">
        <div class="scroll">
          <table>
            <thead><tr><th scope="col">사번</th><th scope="col">이름</th><th scope="col">자격</th></tr></thead>
            <tbody><tr v-for="row in preview.rows" :key="row.employee_code"><td>{{ row.employee_code }}</td><td>{{ row.name }}</td><td>{{ row.skill_codes.map(skillName).join(', ') }}</td></tr></tbody>
          </table>
        </div>
        <div class="row">
          <button :disabled="busy" @click="save">{{ preview.rows.length }}명 등록 확정</button>
          <button class="secondary" :disabled="busy" @click="clear">등록 취소</button>
        </div>
      </template>
    </section>
    <section class="card stack">
      <h2>CSV 내보내기</h2>
      <p class="muted">근무표에는 과거 버전이 포함될 수 있습니다. 버전 상태와 계산 상태를 함께 확인하세요.</p>
      <div class="row">
        <button v-for="[kind, label] in exports" :key="kind" class="secondary" :disabled="busy" @click="download(kind)">{{ label }}</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.inventory {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
  gap: 10px;
}
.inventory a {
  padding: 12px;
  background: var(--raised);
  border-radius: 8px;
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
</style>
