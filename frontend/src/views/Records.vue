<script setup>
import { ref, computed, nextTick, onMounted } from 'vue'
import { onBeforeRouteLeave, useRoute } from 'vue-router'
import Feedback from '../components/Feedback.vue'
import LawReview from '../components/LawReview.vue'
import DemandCalendar from '../components/DemandCalendar.vue'
import { holidayMap } from '../holidays'
import { useWork } from '../work'
import { titles, fields, skillName } from '../records'
import { api, list } from '../api'
const { store, busy, error, note, run, write, rows, base } = useWork()
const route = useRoute()
const tabs = {
  '/employees': ['employees', 'memberships', 'contracts'],
  '/policies': ['law-versions', 'company-policies'],
  '/settings/shifts': ['shifts'],
  '/settings/demands': ['demands'],
  '/my-preferences': store.manager ? ['availability', 'preferences'] : ['availability', 'preferences', 'contracts'],
}[route.path]
const tab = ref(tabs[0]),
  records = ref([]),
  choices = ref({}),
  employee = ref(null)
const form = ref(null),
  editing = ref(null),
  query = ref('')
const through = ref('')
const invite = ref(null)
const endingPolicy = ref(null)
const includeEndedPolicies = ref(false)
const employeePage = ref(1), employeeCount = ref(0), moreEmployees = ref(false)
const activeFilter = ref(''), employeeOrder = ref('pk'), appliedQuery = ref('')
onBeforeRouteLeave(() => !store.user || !form.value || confirm('편집 중인 내용을 닫을까요?'))
const path = computed(() =>
  tab.value === 'contracts' ? 'employees/' + employee.value + '/contracts/' : tab.value + '/',
)
const editable = computed(
  () =>
    tab.value !== 'law-versions' &&
    (store.manager || ['availability', 'preferences'].includes(tab.value)) &&
    (tab.value !== 'contracts' || employee.value),
)
const mutable = computed(() => editable.value)
const canReviewLaws = computed(() => store.manager && store.user.law_reviewer)
const columns = computed(() =>
  fields[tab.value].filter(([key]) => key !== 'employee_id' || store.manager),
)
// 반복 근무 가능 시간은 직원별로 같은 시간대의 요일을 묶어 한 줄로 보여준다.
const grouped = ref(true)
const weekdayNames = fields.availability.find(([key]) => key === 'weekday')[2]
function weekdayRanges(days) {
  const sorted = [...new Set(days)].sort((a, b) => a - b)
  const parts = []
  for (let i = 0; i < sorted.length; i++) {
    let j = i
    while (sorted[j + 1] === sorted[j] + 1) j++
    const first = weekdayNames[sorted[i]]
    const last = weekdayNames[sorted[j]]
    parts.push(j === i ? first : j === i + 1 ? first + ', ' + last : first + '~' + last)
    i = j
  }
  return parts.join(', ')
}
const availabilityGroups = computed(() => {
  if (tab.value !== 'availability') return []
  const people = new Map()
  for (const r of filtered.value) {
    const time = r.start_time === r.end_time ? '종일' : r.start_time.slice(0, 5) + '~' + r.end_time.slice(0, 5)
    const period = r.effective_to ? ' (' + r.effective_from + '~' + r.effective_to + ')' : ''
    const slots = people.get(r.employee_id) || people.set(r.employee_id, new Map()).get(r.employee_id)
    const key = time + period
    slots.set(key, [...(slots.get(key) || []), r.weekday])
  }
  return [...people].map(([id, slots]) => ({
    id,
    name: store.manager ? display(id, 'employees') : '나',
    text: [...slots].map(([key, days]) => weekdayRanges(days) + ' ' + key).join(' · '),
  }))
})
const filtered = computed(() =>
  tab.value === 'employees' ? records.value : records.value.filter((item) =>
    JSON.stringify(item).toLowerCase().includes(query.value.trim().toLowerCase()),
  ),
)
const optionName = {
  employees: (e) => e.name + ' · ' + e.employee_code,
  memberships: (m) => (m.username || '사용자 ' + m.user_id) + (m.role === 'manager' ? ' · 관리자' : ''),
  shifts: (s) => s.code + ' · ' + s.start_time.slice(0, 5),
  'law-versions': (l) => l.law_name + ' ' + l.article_number + ' · ' + l.effective_date,
  'company-policies': (p) => p.title + ' v' + p.version,
}
async function load() {
  records.value = []
  const refs = columns.value.map(([, , t]) => t).filter((t) => optionName[t])
  if (tab.value === 'contracts') refs.push('employees')
  for (const t of refs) {
    const data = t === 'law-versions' ? await list('law-versions/') : await rows(t + '/')
    choices.value[t] = data.map((item) => ({ id: item.id, name: optionName[t](item) }))
  }
  if (tab.value === 'contracts') {
    employee.value ??= choices.value.employees[0]?.id
    if (!employee.value) return
  }
  if (tab.value === 'employees') await loadEmployees(1)
  else if (tab.value === 'company-policies') records.value = await list(base + path.value, {
    include_ended: includeEndedPolicies.value,
  })
  else records.value = tab.value === 'law-versions' ? await list('law-versions/') : await rows(path.value)
  await loadHolidays()
}
// 인력 수요는 기본으로 달력(공휴일 포함)으로 보여주고, 목록 보기로 전환할 수 있다.
const calendarView = ref(true)
const formAtBottom = computed(() => tab.value === 'demands' && calendarView.value)
const pickedDay = ref(null) // 달력에서 고른 날. 위쪽 등록 버튼도 이 날짜로 폼을 채운다.
function createOn(date) {
  start()
  form.value.work_date = date
}
// 인력 수요 목록의 근무일 옆에 공휴일 이름을 붙인다.
const holidays = ref({})
async function loadHolidays() {
  const dates = tab.value === 'demands' ? records.value.map((r) => r.work_date).sort() : []
  holidays.value = dates.length ? await holidayMap(base, dates[0], dates.at(-1)) : {}
}
async function loadEmployees(page) {
  const params = { page, q: appliedQuery.value, ordering: employeeOrder.value }
  if (activeFilter.value !== '') params.is_active = activeFilter.value
  const { data } = await api.get(base + path.value, { params })
  employeePage.value = page
  employeeCount.value = data.count
  moreEmployees.value = !!data.next
  records.value = data.results
}
function searchEmployees() {
  appliedQuery.value = query.value.trim()
  run(() => loadEmployees(1))
}
function change(key) {
  if (busy.value) return
  if (form.value && !confirm('편집 중인 내용을 닫을까요?')) return
  tab.value = key
  query.value = appliedQuery.value = ''
  activeFilter.value = ''
  form.value = null
  invite.value = null
  endingPolicy.value = null
  run(load)
}
function sendInvite() {
  run(async () => {
    await api.post(base + 'invitations/', {
      employee_id: invite.value.id,
      email: invite.value.email,
    })
    invite.value = null
  }, '직원 초대 이메일을 보냈습니다.')
}
onMounted(() => run(load))
function start(item) {
  through.value = ''
  editing.value = item?.id
  form.value = {}
  for (const [key, , type, init] of columns.value) {
    let value = item ? item[key] : (init ?? null)
    if (item && type === 'json') value = JSON.stringify(value)
    if (type === 'skill-needs')
      value = Object.entries(item?.[key] || {}).map(([code, count]) => ({ code, count }))
    if (item && type === 'skills') value = value.join(', ')
    form.value[key] = value
  }
  // 인력 수요 달력에서는 폼이 달력 아래에 열리므로 그 위치로 내려간다.
  if (formAtBottom.value)
    nextTick(() => document.querySelector('#demand-form-slot form')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }))
  else window.scrollTo({ top: 0, behavior: 'smooth' })
}
function save() {
  run(async () => {
    const body = { ...form.value }
    for (const [key, label, type, , optional] of columns.value) {
      if (type === 'json') {
        try {
          body[key] = JSON.parse(body[key])
        } catch {
          throw Error(label + ' 형식을 확인하세요.')
        }
      }
      if (type === 'skills')
        body[key] = (body[key] || '')
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean)
      if (type === 'skill-needs') {
        const entries = body[key].map(({ code, count }) => [code.trim(), count])
        if (entries.some(([code]) => !code) || new Set(entries.map(([code]) => code)).size !== entries.length)
          throw Error('자격 코드를 입력하고 중복된 코드를 제거하세요.')
        body[key] = Object.fromEntries(entries)
      }
      if (optional && body[key] === '') body[key] = null
    }
    if (tab.value === 'preferences') {
      if (!body.request_type.endsWith('_shift')) body.shift_id = null
      if (body.request_type.startsWith('unavailable')) body.relaxable = false
    }
    if (tab.value === 'demands' && !editing.value && through.value) {
      const first = Date.parse(body.work_date),
        last = Date.parse(through.value)
      if (last < first || last - first > 365 * 86400000)
        throw Error('반복 기간은 시작일부터 최대 366일입니다.')
      const demands = []
      for (let day = first; day <= last; day += 86400000) {
        demands.push({ ...body, work_date: new Date(day).toISOString().slice(0, 10) })
      }
      await write('environment/', { demands }, 'patch')
    } else {
      await write(
        path.value + (editing.value ? editing.value + '/' : ''),
        body,
        editing.value ? 'patch' : 'post',
      )
    }
    form.value = null
    await load()
  }, '저장했습니다. 이전 계산 결과의 유효성을 다시 확인하세요.')
}
function action(row) {
  if (!confirm('선택한 항목을 삭제하거나 비활성화할까요?')) return
  run(async () => {
    await write(path.value + row.id + '/', {}, 'delete')
    await load()
  }, '처리했습니다.')
}
function startPolicyVersion(policy) {
  start()
  form.value.title = policy.title
  form.value.content = policy.content
}
function endPolicy() {
  if (!confirm('지정한 날까지 규정을 적용하고 그 이후에는 사용을 종료할까요?')) return
  run(async () => {
    await write(`company-policies/${endingPolicy.value.id}/end/`, { end_date: endingPolicy.value.end_date })
    endingPolicy.value = null
    await load()
  }, '회사 규정 종료일을 저장했습니다.')
}
function locked(key) {
  if (
    tab.value === 'preferences' &&
    ((key === 'shift_id' && !form.value.request_type.endsWith('_shift')) ||
      (key === 'relaxable' && form.value.request_type.startsWith('unavailable')))
  )
    return true
  return (
    !!editing.value &&
    ((tab.value === 'company-policies' && key === 'title') ||
      (tab.value === 'contracts' && key !== 'effective_to') ||
      ['user_id', 'employee_id'].includes(key))
  )
}
function display(value, type, row, key) {
  if (type === 'date' && key === 'work_date' && holidays.value[value]) return value + ' · ' + holidays.value[value]
  if (type === 'bool') return value ? '예' : '아니요'
  if (type === 'skills') return value.map(skillName).join(', ') || '—'
  if (type === 'json') return JSON.stringify(value)
  // 근무 가능 패턴은 시작과 종료가 같으면 하루 종일이다.
  if (type === 'time' && row?.start_time && row.start_time === row.end_time) return key === 'start_time' ? '종일' : '—'
  if (type === 'time') return value?.slice(0, 5) ?? '—'
  if (typeof type === 'object') return type[value] || value
  if (optionName[type])
    return choices.value[type]?.find((c) => c.id === value)?.name || value || '—'
  return value ?? '—'
}
</script>
<template>
  <div class="stack">
    <Feedback :busy :error :note />
    <LawReview v-if="route.path === '/policies' && canReviewLaws" />
    <div class="segments" v-if="tabs.length > 1">
      <button
        :disabled="busy"
        v-for="key in tabs"
        :key="key"
        :aria-pressed="key === tab"
        :class="{ secondary: key !== tab }"
        @click="change(key)"
      >
        {{ titles[key] }}
      </button>
    </div>
    <p class="muted" v-if="route.path === '/policies'">
      회사 규정은 제목별로 새 버전이 저장됩니다. 계산에 쓰는 규칙 값은 법령 규칙·사내 규정 규칙 화면에서 관리합니다.
    </p>
    <p v-if="tab === 'memberships'" class="muted">
      직원이 가입 후 확인한 사용자 번호로 소속을 만들고 직원 정보에서 해당 소속을 선택하세요.
    </p>
    <label v-if="tab === 'contracts'"
      >계약 대상
      <select v-model="employee" :disabled="busy" @change="change(tab)">
        <option v-for="o in choices.employees" :key="o.id" :value="o.id">{{ o.name }}</option>
      </select>
    </label>
    <Teleport defer to="#demand-form-slot" :disabled="!formAtBottom">
    <form class="card stack" v-if="form" @submit.prevent="save">
      <h2>{{ titles[tab] }} {{ editing ? '수정' : '등록' }}</h2>
      <fieldset class="grid" :disabled="busy">
        <label v-for="[key, label, type, , optional] in columns" :key="key"
          >{{ label }}
          <select
            v-if="optionName[type]"
            :aria-label="label"
            v-model="form[key]"
            :required="!optional"
            :disabled="locked(key)"
          >
            <option :value="null">{{ optional ? '없음' : '선택하세요' }}</option>
            <option v-for="o in choices[type]" :key="o.id" :value="o.id">{{ o.name }}</option>
          </select>
          <select v-else-if="typeof type === 'object'" v-model="form[key]" :disabled="locked(key)">
            <option v-for="(name, k) in type" :key="k" :value="k">{{ name }}</option>
          </select>
          <select v-else-if="type === 'bool'" v-model="form[key]" :disabled="locked(key)">
            <option :value="true">예</option>
            <option :value="false">아니요</option>
          </select>
          <textarea v-else-if="type === 'long'" required v-model="form[key]"></textarea>
          <div v-else-if="type === 'skill-needs'">
            <div v-for="(need, index) in form[key]" :key="index" class="row">
              <input v-model="need.code" aria-label="자격 코드" placeholder="자격 코드" required />
              <input v-model.number="need.count" aria-label="필요 인원" type="number" min="1" required />
              <button type="button" class="secondary" @click="form[key].splice(index, 1)">제거</button>
            </div>
            <button type="button" class="secondary" @click="form[key].push({ code: '', count: 1 })">자격 추가</button>
          </div>
          <input
            v-else
            :type="['date', 'number', 'time'].includes(type) ? type : 'text'"
            :min="type === 'number' ? 0 : undefined"
            :required="!optional && type !== 'skills'"
            :disabled="locked(key)"
            v-model="form[key]"
          />
        </label>
        <label v-if="tab === 'demands' && !editing"
          >매일 반복할 마지막 날 (선택)<input type="date" :min="form.work_date" v-model="through"
        /></label>
      </fieldset>
      <p class="muted" v-if="tab === 'preferences'">
        종일 요청은 교대 없이 저장하며, 근무 불가 조건은 조율 대상에서 제외합니다.
      </p>
      <div class="row">
        <button :disabled="busy">저장</button
        ><button class="secondary" type="button" @click="form = null">취소</button>
      </div>
    </form>
    </Teleport>
    <form v-if="tab === 'company-policies' && endingPolicy" class="card stack" @submit.prevent="endPolicy">
      <h2>{{ endingPolicy.title }} 사용 종료</h2>
      <label>마지막 적용일<input v-model="endingPolicy.end_date" required type="date" :min="endingPolicy.effective_date" /></label>
      <div class="row">
        <button :disabled="busy">종료일 저장</button>
        <button type="button" class="secondary" @click="endingPolicy = null">취소</button>
      </div>
    </form>
    <div class="stack card">
      <div class="row">
        <h2>{{ titles[tab] }} · {{ tab === 'employees' ? employeeCount : filtered.length }}</h2>
        <input
          v-if="tab !== 'employees'"
          type="search"
          v-model="query"
          aria-label="목록에서 검색"
          placeholder="목록에서 검색"
          class="push"
        />
        <button v-if="editable && !form && !endingPolicy" :disabled="busy" @click="tab === 'demands' && calendarView && pickedDay ? createOn(pickedDay) : start()">
          + {{ titles[tab] }} 등록
        </button>
      </div>
      <label v-if="tab === 'company-policies'" class="row">
        <input type="checkbox" v-model="includeEndedPolicies" :disabled="busy" @change="run(load)" /> 종료된 규정 보기
      </label>
      <form v-if="tab === 'employees'" class="row" @submit.prevent="searchEmployees">
        <label>이름 또는 사번<input type="search" v-model="query" maxlength="50" :disabled="busy" /></label>
        <label>활성 상태<select v-model="activeFilter" :disabled="busy">
          <option value="">전체</option><option value="true">활성</option><option value="false">비활성</option>
        </select></label>
        <label>정렬<select v-model="employeeOrder" :disabled="busy">
          <option value="pk">등록 번호순</option><option value="name">이름순</option><option value="employee_code">사번순</option>
        </select></label>
        <button class="secondary" :disabled="busy">직원 검색</button>
      </form>
      <form v-if="invite" class="stack" @submit.prevent="sendInvite">
        <h3>{{ invite.name }} 직원 초대</h3>
        <label>초대받을 이메일<input v-model.trim="invite.email" type="email" maxlength="254" required /></label>
        <div class="row">
          <button :disabled="busy">초대 이메일 보내기</button>
          <button type="button" class="secondary" :disabled="busy" @click="invite = null">초대 취소</button>
        </div>
      </form>
      <p v-if="tab === 'law-versions' && !canReviewLaws" class="muted">
        이 계정은 법령 원문을 조회할 수 있습니다. 공식 원문 갱신은 법령 검토 담당자에게 요청하세요.
      </p>
      <div v-if="tab === 'availability' && filtered.length" class="row">
        <button type="button" class="secondary" @click="grouped = !grouped">
          {{ grouped ? '요일별로 펼쳐 수정' : '직원별로 묶어 보기' }}
        </button>
      </div>
      <div v-if="tab === 'demands'" class="row">
        <button type="button" class="secondary" :disabled="!!form" @click="calendarView = !calendarView; calendarView || run(loadHolidays)">
          {{ calendarView ? '목록으로 보기' : '달력으로 보기' }}
        </button>
      </div>
      <DemandCalendar
        v-if="tab === 'demands' && calendarView"
        :base
        :demands="records"
        :shifts="choices.shifts || []"
        :editable="mutable"
        :busy
        @create="createOn"
        @select="pickedDay = $event"
        @edit="start"
        @remove="action"
      >
        <div id="demand-form-slot"></div>
      </DemandCalendar>
      <div v-else-if="!filtered.length && !busy && !error && tab === 'law-versions' && !records.length" class="stack">
        <p>저장된 법령 원문이 없습니다.</p>
        <p v-if="canReviewLaws" class="muted">
          위의 법령 검토에서 기간별 검증본 갱신을 펼치세요.
        </p>
      </div>
      <p v-else-if="!filtered.length && !busy" class="muted">
        표시할 {{ titles[tab] }} 내역이 없습니다.
      </p>
      <div v-else-if="tab === 'availability' && grouped" class="scroll" tabindex="0" role="region" :aria-label="titles[tab] + ' 요약'">
        <table>
          <thead><tr><th scope="col">직원</th><th scope="col">가능 요일과 시간</th></tr></thead>
          <tbody>
            <tr v-for="g in availabilityGroups" :key="g.id">
              <th scope="row">{{ g.name }}</th>
              <td>{{ g.text }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="scroll" tabindex="0" role="region" :aria-label="titles[tab] + ' 목록'" v-else>
        <table>
          <thead>
            <tr>
              <th v-for="[key, label] in columns" :key="key">{{ label.split(' (예시')[0].split(' (쉼표')[0] }}</th>
              <th v-if="tab === 'shifts'">실근로</th>
              <th v-if="tab === 'company-policies'">버전·종료일</th>
              <th v-if="mutable">관리</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in filtered" :key="r.id">
              <td v-for="[k, , t] in columns" :key="k">
                <span v-if="t === 'skill-needs'">{{ Object.entries(r[k] || {}).map(([code, count]) => skillName(code) + ' ' + count + '명').join(', ') || '—' }}</span>
                <details v-else-if="t === 'long'">
                  <summary>전문 보기</summary>
                  <pre>{{ r[k] }}</pre>
                </details>
                <a
                  v-else-if="t === 'link' && /^https?:\/\//.test(r[k])"
                  :href="r[k]"
                  target="_blank"
                  rel="noopener"
                  >원문</a
                >
                <template v-else>{{ display(r[k], t, r, k) }}</template>
              </td>
              <td v-if="tab === 'shifts'">{{ r.working_minutes }}분</td>
              <td v-if="tab === 'company-policies'">v{{ r.version }}<span v-if="r.end_date"> · {{ r.end_date }}까지</span></td>
              <td v-if="mutable">
                <template v-if="tab === 'company-policies'">
                  <button class="secondary" :disabled="busy || !!form || !!endingPolicy" @click="startPolicyVersion(r)">새 버전</button>
                  <button v-if="!r.end_date" class="secondary" :disabled="busy || !!form || !!endingPolicy"
                    @click="endingPolicy = { ...r }">사용 종료</button>
                </template>
                <button v-if="tab !== 'company-policies' || !r.end_date"
                  class="secondary" :disabled="busy || !!form || !!endingPolicy" @click="start(r)">수정</button>
                <button
                  v-if="tab === 'employees' && r.is_active && !r.membership_id"
                  class="secondary"
                  :disabled="busy || !!form || !!invite"
                  @click="invite = { id: r.id, name: r.name, email: '' }"
                >이메일 초대</button>
                <button
                  class="danger"
                  v-if="tab !== 'contracts' && r.is_active !== false && (tab !== 'company-policies' || !r.end_date)"
                  :disabled="busy || !!form || !!endingPolicy"
                  @click="action(r)"
                >
                  {{ r.is_active ? '비활성화' : '삭제' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="tab === 'employees' && (employeePage > 1 || moreEmployees)" class="row">
        <button class="secondary" :disabled="busy || employeePage === 1" @click="run(() => loadEmployees(employeePage - 1))">이전</button>
        <span>{{ employeePage }}쪽</span>
        <button class="secondary" :disabled="busy || !moreEmployees" @click="run(() => loadEmployees(employeePage + 1))">다음</button>
      </div>
    </div>
  </div>
</template>
<style scoped>
td button + button {
  margin-left: 6px;
}
td:last-child:has(button) {
  position: sticky;
  right: 0;
  background: var(--panel);
  box-shadow: -1px 0 var(--line);
}
th:last-child {
  z-index: 2;
}
table:has(td:last-child button) th:last-child {
  right: 0;
}
@media (max-width: 600px) {
  td:last-child:has(button),
  table:has(td:last-child button) th:last-child {
    right: auto;
  }
}

pre {
  width: min(420px, 70vw);
}
</style>
