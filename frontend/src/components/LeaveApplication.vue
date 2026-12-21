<script setup>
import { computed, ref } from 'vue'
defineProps({ shifts: Array, busy: Boolean })
const emit = defineEmits(['submit'])
const provisional = ref(false)
const start = ref('')
const end = ref('')
const selections = ref([])
const invalid = computed(() => start.value && end.value && start.value >= end.value)
function add() {
  const last = selections.value.at(-1)
  let day = start.value.slice(0, 10)
  if (last?.work_date)
    day = new Date(Date.parse(last.work_date) + 86400000).toISOString().slice(0, 10)
  selections.value.push({ work_date: day, shift_id: last?.shift_id || null })
}
function submit() {
  if (invalid.value) return
  const body = { leave_type: 'annual', start_at: start.value, end_at: end.value }
  if (provisional.value) body.provisional_shifts = selections.value
  emit('submit', body)
}
</script>
<template>
  <form class="stack" @submit.prevent="submit">
    <h2>연차 신청</h2>
    <div class="segments">
      <button
        type="button"
        :class="{ secondary: provisional }"
        :aria-pressed="!provisional"
        @click="provisional = false"
      >
        예정표 기준
      </button>
      <button
        type="button"
        :class="{ secondary: !provisional }"
        :aria-pressed="provisional"
        @click="provisional = true"
      >
        예정표 전 사전 신청
      </button>
    </div>
    <p class="muted">한국 시각 기준으로 휴게를 제외한 근로분을 계산합니다.</p>
    <div class="grid">
      <label>시작<input required type="datetime-local" v-model="start" /></label>
      <label>종료<input required type="datetime-local" :min="start" v-model="end" /></label>
    </div>
    <p class="error" v-if="invalid">종료 시각은 시작 시각보다 늦어야 합니다.</p>
    <template v-if="provisional">
      <p class="warn">
        인력 수요가 등록된 교대의 시작일과 시간을 지정하세요. 확정표의 교대와 날짜별 근로분이 일치할
        때 승인할 수 있습니다. 신청 시 연차는 차감되지 않습니다.
      </p>
      <p class="muted" v-if="!shifts.length">관리자에게 교대와 인력 수요 등록을 요청하세요.</p>
      <div v-for="(item, i) in selections" :key="i" class="row">
        <label>근무일<input type="date" required v-model="item.work_date" /></label>
        <label
          >예상 교대<select aria-label="예상 교대" required v-model="item.shift_id">
            <option :value="null">교대 선택</option>
            <option v-for="s in shifts" :key="s.id" :value="s.id">
              {{ s.code }} · {{ s.start_time.slice(0, 5) }} ~ {{ s.cross_midnight ? '익일 ' : ''
              }}{{ s.end_time.slice(0, 5) }}
            </option>
          </select></label
        >
        <button type="button" class="danger" @click="selections.splice(i, 1)">제외</button>
      </div>
      <div>
        <button
          class="secondary"
          type="button"
          @click="add"
          :disabled="!start || !shifts.length || selections.length >= 366"
        >
          + 예상 교대 추가
        </button>
      </div>
    </template>
    <div>
      <button :disabled="busy || !!invalid || (provisional && !selections.length)">
        {{ provisional ? '사전 신청' : '신청' }}
      </button>
    </div>
  </form>
</template>
