<script setup>
import { onMounted, ref } from 'vue'
import { api, explain } from '../api'
import Feedback from './Feedback.vue'

defineProps({ saving: Boolean })
const emit = defineEmits(['use'])
const path = 'datasets/workspace/'
const copies = ref([])
const editing = ref(null)
const busy = ref(false)
const error = ref('')
const note = ref('')
const labels = {
  work_hours: '근로시간',
  job_codes: '직종 코드',
  over_24h_flag: '24시간 초과',
  weekday: '요일',
  start: '시작',
  end: '종료',
  elapsed_minutes: '경과 분',
  variable: '지표',
  value: '값',
  companies: '기업 수',
  workers: '직원 수',
  instance: '사례',
  size: '규모',
  horizon: '기간',
  pressure: '강도',
}
async function send(method, data) {
  if (busy.value) return
  busy.value = true
  error.value = note.value = ''
  try {
    const result = await api({ url: path, method, data })
    copies.value = result.data
    editing.value = null
    note.value = {
      get: '',
      post: '개인 작업공간에 복사했습니다.',
      patch: '변경 내용을 저장했습니다.',
      delete: '개인 사본을 삭제했습니다.',
    }[method]
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
function edit({ id, version, working_minutes, note }) {
  editing.value = { id, version, working_minutes, note }
}
function remove({ id, version }) {
  if (confirm('저장한 개인 사본과 메모를 삭제할까요?')) send('delete', { id, version })
}
function copy(scenario_id, working_minutes) {
  if (editing.value && !confirm('작성 중인 메모를 닫고 새 사례를 복사할까요?')) return
  send('post', { scenario_id, working_minutes })
}
defineExpose({ copy })
onMounted(() => send('get'))
</script>
<template>
  <section class="card stack">
    <div class="row">
      <h2>개인 작업공간</h2>
      <span class="badge">{{ copies.length }} / 20</span>
      <span class="muted push">로그아웃 후에도 이 계정에 보관됩니다.</span>
    </div>
    <Feedback :busy :error :note />
    <p v-if="!copies.length && !busy && !error" class="muted">
      사례의 ‘개인 복사’를 누르면 출처와 비교 조건을 저장하고 메모를 남길 수 있어요.
    </p>
    <details v-for="c in copies" :key="c.id">
      <summary>
        {{ c.source_key }} · 목표 {{ c.working_minutes }}분 <small>{{ c.title }}</small>
      </summary>
      <div class="stack">
        <p class="muted">
          {{ c.source_version }} · {{ c.license }} · {{ c.created_at.slice(0, 10) }} 저장
        </p>
        <div class="row">
          <span v-for="(value, k) in c.snapshot" :key="k" class="badge"
            >{{ labels[k] || k }}
            {{ typeof value === 'boolean' ? (value ? '예' : '아니요') : value }}</span
          >
        </div>
        <form class="stack" v-if="editing?.id === c.id" @submit.prevent="send('patch', editing)">
          <label
            >목표 근로분<input
              v-model.number="editing.working_minutes"
              type="number"
              min="1"
              max="1440"
              required
          /></label>
          <label
            >메모<textarea
              v-model.trim="editing.note"
              placeholder="비교할 내용을 기록하세요. 개인정보는 입력하지 마세요."
              maxlength="300"
            ></textarea>
          </label>
          <div class="row">
            <button :disabled="busy">사본 저장</button
            ><button type="button" class="secondary" :disabled="busy" @click="editing = null">
              취소
            </button>
          </div>
        </form>
        <template v-else>
          <p v-if="c.note" class="memo">{{ c.note }}</p>
          <div class="row">
            <button
              v-if="c.classification === 'actual_daily_work_hours'"
              :disabled="saving || busy"
              @click="emit('use', c)"
            >
              이 목표로 추천
            </button>
            <button class="secondary" :disabled="busy || !!editing" @click="edit(c)">
              목표·메모 수정
            </button>
            <button class="danger" :disabled="busy || !!editing" @click="remove(c)">
              사본 삭제
            </button>
          </div>
        </template>
      </div>
    </details>
  </section>
</template>
<style scoped>
details {
  border-top: 1px solid var(--line);
  padding-top: 14px;
}
small {
  padding-left: 6px;
}
.memo {
  white-space: pre-wrap;
}
</style>
