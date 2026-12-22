<script setup>
import { computed, ref, watch } from 'vue'
import { api, explain } from '../api'

const props = defineProps({
  base: String,
  people: Array,
  startDate: String,
  endDate: String,
})
const employee = ref(null)
const days = ref([])
const busy = ref(false)
const error = ref('')
const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(new Date())
const start = computed(() => props.startDate || today)
const end = computed(() => props.endDate || start.value)
const labels = {
  assigned: '이미 확정된 배정이 있습니다.',
  unavailable: '종일 근무 불가입니다.',
  no_demand: '등록된 교대 수요가 없습니다.',
  filtered: '등록 조건을 충족하는 교대가 없습니다.',
}

watch([employee, start, end], async ([id, first, last], _, onCleanup) => {
  days.value = []
  error.value = ''
  busy.value = false
  if (!id) return
  if (last < first) {
    error.value = '종료일은 시작일 이후로 지정하세요.'
    return
  }
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  busy.value = true
  try {
    const { data } = await api.get(props.base + 'employees/' + id + '/availability/', {
      params: { start_date: first, end_date: last },
      signal: controller.signal,
    })
    if (!controller.signal.aborted) days.value = data.days
  } catch (cause) {
    if (!controller.signal.aborted) error.value = explain(cause)
  } finally {
    if (!controller.signal.aborted) busy.value = false
  }
})
</script>

<template>
  <details class="card">
    <summary>직원별 가능 시간</summary>
    <div class="stack">
      <label class="availability-employee">직원 선택
        <select v-model="employee">
          <option :value="null">선택하세요</option>
          <option v-for="person in people.filter((row) => row.is_active)" :key="person.id" :value="person.id">
            {{ person.name }} · {{ person.employee_code }}
          </option>
        </select>
      </label>
      <p v-if="!startDate" class="muted">기간을 선택하기 전에는 오늘의 교대를 조회합니다.</p>
      <p v-if="employee" class="muted">
        {{ start }}<span v-if="start !== end"> ~ {{ end }}</span> · 계약, 휴가, 날짜별 근무사항과 확정 배정 기준입니다.
        최종 배정에는 전체 직원의 조건이 함께 적용됩니다.
      </p>
      <p v-if="busy" role="status">가능 시간을 조회하고 있습니다…</p>
      <p v-else-if="error" class="error" role="alert">{{ error }}</p>
      <div v-else-if="days.length" class="scroll">
        <table>
          <thead><tr><th scope="col">날짜</th><th scope="col">가능한 교대와 시간</th></tr></thead>
          <tbody>
            <tr v-for="day in days" :key="day.date">
              <th scope="row">{{ day.date }}</th>
              <td v-if="day.shifts.length">
                <div class="row">
                  <span v-for="shift in day.shifts" :key="shift.id" class="badge">
                    {{ shift.code }} {{ shift.start_time.slice(0, 5) }} ~
                    {{ shift.cross_midnight ? '익일 ' : '' }}{{ shift.end_time.slice(0, 5) }}
                  </span>
                </div>
              </td>
              <td v-else class="muted">{{ labels[day.status] }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </details>
</template>

<style scoped>
.availability-employee { max-width: 360px; }
td { white-space: normal; }
</style>
