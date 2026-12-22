<script setup>
import { computed, onMounted, ref } from 'vue'
import { api, explain } from '../api'
import Feedback from './Feedback.vue'

const names = {
  daily_work_limit: '일일 기본 근로시간',
  weekly_work_limit: '주간 기본 근로시간',
  weekly_overtime_limit: '주간 연장근로 한도',
  overtime_agreement_required: '연장근로 합의 필요',
  break_rules: '최소 휴게시간',
  weekly_rest_min_days: '최소 주휴일 기준',
  weekly_rest_eligibility: '주휴일 적용 자격',
  night_work_period: '야간근로 시간대',
}
const statuses = { pending: '검토 대기', approved: '승인 기록', rejected: '반려',
  running: '진행 중', complete: '완료', failed: '실패' }
const kinds = { sync: '원문 수집', analysis: 'LLM 분석', decision: '검토 결정' }
const data = ref(null)
const busy = ref(false)
const error = ref('')
const note = ref('')
const decisionNote = ref('')
const syncDates = ref({})
const pending = computed(() => data.value?.review?.status === 'pending')
const canSync = computed(() => data.value?.configured.law && !busy.value)

function currentSyncDates() {
  const start = data.value.today
  const end = new Date(start)
  end.setUTCDate(end.getUTCDate() + 31)
  return { start_date: start, end_date: end.toISOString().slice(0, 10) }
}

function sync(dates) {
  return action('sync/', dates, '공식 원문 동기화를 완료했습니다.')
}

function previous(article) {
  return data.value.previous_articles.find((row) =>
    row.external_law_id === article.external_law_id && row.article_number === article.article_number &&
    row.effective_date === article.effective_date,
  ) || [...data.value.previous_articles].reverse().find((row) =>
    row.external_law_id === article.external_law_id && row.article_number === article.article_number,
  )
}
const changed = computed(() => (data.value?.articles || []).filter((article) => {
  const before = previous(article)
  return !before || before.content !== article.content || before.effective_date !== article.effective_date
}))

function display(value, unit) {
  if (value === true) return '필요'
  if (value === false) return '해당 없음'
  if (typeof value === 'number') return value + (unit === 'minutes' ? '분' : '일')
  return JSON.stringify(value, null, 2)
}

function effective(row) {
  const matching = data.value.approved_sources.filter((article) =>
    row.evidence.some((e) => e.source === [
      article.external_law_id, article.article_number, article.effective_date, article.edition,
    ].join('/')),
  )
  return matching.map((article) => article.effective_date).sort().at(-1)
}

async function load() {
  data.value = (await api.get('law-review/')).data
  if (!syncDates.value.start_date) {
    syncDates.value = currentSyncDates()
  }
}

async function run(task, success = '') {
  if (busy.value) return
  error.value = note.value = ''
  busy.value = true
  try {
    await task()
    note.value = success
  } catch (cause) {
    error.value = explain(cause)
  } finally {
    busy.value = false
  }
}

function action(path, body, success) {
  return run(async () => {
    try {
      await api.post('law-review/' + path, body, { timeout: 240000 })
    } finally {
      await load()
    }
  }, success)
}
onMounted(() => run(load))
</script>

<template>
  <section class="card stack">
    <h2>법령 검토</h2>
    <Feedback :busy :error :note />
    <template v-if="data">
      <p v-if="!data.fresh" class="warn">법령 최신성을 확인할 수 없습니다. 마지막 성공 시각을 확인하세요.</p>
      <p class="muted">법령 API {{ data.configured.law ? '설정됨' : '미설정' }} · GMS {{ data.configured.llm ? '설정됨' : '미설정' }}</p>
      <div class="row">
        <button type="button" :disabled="!canSync" @click="sync(currentSyncDates())">현행 법령 갱신</button>
      </div>
      <details>
        <summary>조회 기간 변경</summary>
        <form class="row" @submit.prevent="sync(syncDates)">
          <label>조회 시작일<input v-model="syncDates.start_date" type="date" :disabled="busy" required /></label>
          <label>조회 종료일<input v-model="syncDates.end_date" type="date" :min="syncDates.start_date" :disabled="busy" required /></label>
          <button class="secondary" :disabled="!canSync">선택한 기간 갱신</button>
        </form>
      </details>
      <details open>
        <summary>현재 규칙</summary>
        <div class="law-grid">
          <article v-for="(label, key) in names" :key="key" class="card stack">
            <h3>{{ label }}</h3>
            <template v-if="data.approved[key]">
              <div>{{ display(data.approved[key].value, data.approved[key].unit) }}</div>
              <p class="muted">{{ effective(data.approved[key]) || '시행일 별도 검토' }} · {{
                effective(data.approved[key]) > data.today ? '시행 예정' : '승인 기록'
              }} · {{ data.can_decide || !data.fresh ? '최신 버전 재검토' : data.engine_ready_types.includes(key) ? '사업장 제약 승인 후 연결 가능' : '엔진 연동 대기' }}</p>
              <small v-for="source in data.approved[key].evidence" :key="source.source + source.quote">{{ source.source }}</small>
            </template>
            <p v-else class="muted">승인 기록 없음</p>
          </article>
        </div>
      </details>
      <details>
        <summary>변경 검토</summary>
        <div class="stack">
          <p v-if="data.source_conflict" class="warn">같은 시행일에 다른 원문이 들어왔습니다. 저장한 원문과 신규 수집본을 비교하세요.</p>
          <p v-else-if="data.review_outdated" class="warn">새 원문을 받았습니다. 현재 제안은 이전 원문 기준입니다.</p>
          <div class="row">
            <button class="secondary" :disabled="busy || !data.last_success || !data.configured.llm"
              @click="action('analyze/', { force: !!data.review }, '검토 제안을 저장했습니다.')">
              {{ data.review ? '재분석' : 'LLM 분석' }}
            </button>
          </div>
          <p v-if="!data.review" class="muted">등록된 LLM 제안이 없습니다.</p>
          <template v-else>
            <p><b>{{ statuses[data.review.status] }}</b> · {{ data.review.model }} · {{ data.review.prompt_version }}</p>
            <p>{{ data.review.proposal.summary }}</p>
            <article v-for="row in data.review.proposal.variables" :key="row.name" class="card stack">
              <h3>{{ names[row.name] }}</h3>
              <div class="law-grid">
                <p>이전 승인값 {{ data.previous_approved[row.name] ? display(data.previous_approved[row.name].value, row.unit) : '없음' }}</p>
                <p>제안값 {{ display(row.value, row.unit) }}</p>
              </div>
              <p>{{ row.applies_to }}</p>
              <p>조건 · {{ row.conditions.join(' · ') }}</p>
              <p>예외 · {{ row.exceptions.join(' · ') || '제안에 기록된 예외 없음' }}</p>
              <blockquote v-for="entry in row.evidence" :key="entry.source + entry.quote">{{ entry.quote }}</blockquote>
              <p class="muted">{{ row.name === 'break_rules' && data.review.engine_supported ? '휴게 규칙 형식 지원 · 사업장 제약 승인 필요' : '엔진 연동 대기' }}</p>
            </article>
            <p v-for="issue in data.review.proposal.questions" :key="'q' + issue" class="warn">확인 필요 · {{ issue }}</p>
            <p v-for="issue in data.review.proposal.unsupported" :key="'u' + issue" class="warn">미지원 · {{ issue }}</p>
            <p v-if="data.review.decided_at">
              검토자 #{{ data.review.decided_by }} · {{ new Date(data.review.decided_at).toLocaleString('ko-KR') }} · {{ data.review.decision_note }}
            </p>
            <div v-if="pending" class="stack">
              <label>검토 의견<input v-model.trim="decisionNote" maxlength="1000" /></label>
              <div class="row">
                <button :disabled="busy || !data.can_decide || !decisionNote || data.review.proposal.questions.length || data.review.proposal.unsupported.length || !data.review.proposal.variables.length"
                  @click="action(data.review.id + '/decision/', { decision: 'approved', note: decisionNote }, '승인 기록을 저장했습니다.')">승인</button>
                <button class="secondary" :disabled="busy || !data.can_decide || !decisionNote"
                  @click="action(data.review.id + '/decision/', { decision: 'rejected', note: decisionNote }, '반려했습니다.')">반려</button>
              </div>
            </div>
          </template>
          <details v-for="article in changed" :key="[article.external_law_id, article.article_number, article.edition].join('/')">
            <summary>{{ article.law_name }} {{ article.article_number }} · {{ article.effective_date }}</summary>
            <div class="law-grid">
              <div><h3>이전 원문</h3><pre>{{ previous(article)?.content || '이전 원문 없음' }}</pre></div>
              <div><h3>수집 원문</h3><pre>{{ article.content }}</pre></div>
            </div>
            <p v-if="article.missing_text" class="warn">첨부 본문 확인 필요</p>
            <a :href="article.attachment_url || article.source_url" target="_blank" rel="noopener noreferrer">공식 출처</a>
          </details>
        </div>
      </details>
      <details>
        <summary>수집 이력</summary>
        <div class="stack">
          <p>마지막 성공 · {{ data.last_success ? new Date(data.last_success).toLocaleString('ko-KR') : '수집 이력 없음' }}</p>
          <p v-if="data.next_due" class="muted">다음 확인 기준 · {{ new Date(data.next_due).toLocaleString('ko-KR') }}</p>
          <article v-for="item in data.runs" :key="item.id" class="card stack">
            <b>{{ kinds[item.kind] }} · {{ statuses[item.status] }}</b>
            <p class="muted">{{ new Date(item.started_at).toLocaleString('ko-KR') }} · {{ item.changes.length }}개 변경 기록</p>
            <p v-if="item.error" class="warn">{{ item.error }}</p>
            <p v-for="(change, index) in item.changes" :key="index">
              {{ change.law && change.article ? change.law + ' ' + change.article + ' · ' + change.date : '관련 조문 또는 시행 정보 변경' }}
            </p>
          </article>
        </div>
      </details>
    </template>
  </section>
</template>

<style scoped>
.law-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 12px;
}
pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 42vh; overflow: auto; }
blockquote { margin: 0; padding-inline-start: 12px; border-inline-start: 3px solid var(--line); }
</style>
