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
const analysisDecisionNote = ref('')
const reviewDetails = ref(null)
const previewDetails = ref(null)
const syncDates = ref({})
const previewLaws = ref([])
const periodLaws = ref([])
const previewProposal = ref(null)
const savedAnalysisAt = ref(null)
const evidenceDialog = ref(null)
const selectedEvidence = ref(null)
const pending = computed(() => data.value?.review?.status === 'pending')
const canSync = computed(() => data.value?.configured.law && !busy.value)

function currentSyncDates() {
  const start = data.value.today
  const end = new Date(start)
  end.setUTCDate(end.getUTCDate() + 31)
  return { start_date: start, end_date: end.toISOString().slice(0, 10) }
}

function sync(dates) {
  return run(async () => {
    periodLaws.value = []
    try {
      await api.post('law-review/sync/', dates, { timeout: 240000 })
      note.value = '공식 원문 동기화를 완료했습니다.'
      if (data.value.configured.llm) {
        try {
          await api.post('law-review/analyze/', {}, { timeout: 240000 })
          note.value = '검증본과 규칙 검토 제안을 준비했습니다.'
        } catch (analysisError) {
          error.value = `검증본은 저장했습니다. 규칙 검토 제안을 준비하지 못했습니다. ${explain(analysisError)}`
        }
      }
    } catch (cause) {
      error.value = explain(cause)
      if (cause.response?.status === 502) {
        try {
          const { data: result } = await api.post('law-review/preview/period/', dates, { timeout: 240000 })
          periodLaws.value = result.laws
          error.value = '기간별 검증본을 저장하지 못했습니다. 선택한 기간의 시행본은 아래에서 확인할 수 있습니다.'
        } catch (previewError) {
          error.value += ` 원문 조회도 실패했습니다. ${explain(previewError)}`
        }
      }
    } finally {
      await load()
    }
  })
}

function analyzePreview() {
  return run(async () => {
    previewProposal.value = null
    const { data: result } = await api.post('law-review/preview/analyze/', {}, { timeout: 240000 })
    previewLaws.value = result.laws
    previewProposal.value = result.proposal
    savedAnalysisAt.value = result.saved_at || null
    if (previewDetails.value) previewDetails.value.open = true
    if (result.id) {
      data.value.saved_analysis = result
      analysisDecisionNote.value = ''
    }
    if (result.analysis_error) error.value = result.analysis_error
    if (result.reused) note.value = '같은 원문의 기존 분석을 불러왔습니다.'
    else if (result.saved_at) note.value = '현행 법령 분석을 저장했습니다.'
  })
}

function decideAnalysis(decision) {
  return run(async () => {
    const id = data.value.saved_analysis.id
    const { data: result } = await api.post(`law-review/preview/${id}/decision/`, {
      decision, note: analysisDecisionNote.value,
    })
    data.value.saved_analysis = result
    analysisDecisionNote.value = ''
  }, decision === 'approved' ? '근거 검토 승인 기록을 저장했습니다.' : '근거 검토 반려 기록을 저장했습니다.')
}

function openReview() {
  reviewDetails.value.open = true
  reviewDetails.value.scrollIntoView({ block: 'start' })
}

function showEvidence(row) {
  selectedEvidence.value = row
  evidenceDialog.value.showModal()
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
    if (success) note.value = success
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
onMounted(() => run(async () => {
  await load()
  const saved = data.value.saved_analysis
  if (saved) {
    previewLaws.value = saved.laws
    previewProposal.value = saved.proposal
    savedAnalysisAt.value = saved.saved_at
  }
}))
</script>

<template>
  <section class="card stack">
    <h2>법령 검토</h2>
    <Feedback :busy :error :note />
    <template v-if="data">
      <p v-if="!data.fresh" class="warn">법령 최신성을 확인할 수 없습니다. 마지막 성공 시각을 확인하세요.</p>
      <p class="muted">법령 API {{ data.configured.law ? '설정됨' : '미설정' }} · GMS {{ data.configured.llm ? '설정됨' : '미설정' }}</p>
      <div class="row">
        <button type="button" :disabled="!canSync" @click="analyzePreview">현행 법령 불러오기</button>
      </div>
      <details v-if="previewLaws.length" ref="previewDetails" open>
        <summary>공식 원문 조회</summary>
        <div class="stack">
        <p class="muted">조회용입니다. 근무표에 적용할 규칙은 시행일 검증과 승인이 필요합니다.</p>
        <div v-if="previewProposal" class="stack">
          <h3>근무표에 필요한 법령 근거</h3>
          <p v-if="savedAnalysisAt" class="muted">분석 저장 · {{ new Date(savedAnalysisAt).toLocaleString('ko-KR') }}</p>
          <div v-if="data.saved_analysis" class="row">
            <button type="button" class="secondary" @click="openReview">변경 검토로 이동</button>
          </div>
          <p v-if="!previewProposal.variables.length">선택된 근거 구절이 없습니다.</p>
          <article v-for="row in previewProposal.variables" :key="row.name" class="row evidence-row">
            <div><strong>{{ names[row.name] }}</strong> <span v-if="row.value">{{ row.value }}</span></div>
            <button type="button" class="secondary" :aria-label="`${names[row.name]} 근거 보기`" @click="showEvidence(row)">근거 보기</button>
          </article>
          <p v-for="issue in previewProposal.questions" :key="'preview-question-' + issue" class="warn">확인 필요 · {{ issue }}</p>
          <p v-for="issue in previewProposal.unsupported" :key="'preview-unsupported-' + issue" class="warn">미지원 · {{ issue }}</p>
        </div>
        <details v-for="law in previewLaws" :key="law.law_id">
          <summary>{{ law.name }} · 공포 {{ law.announced_at }} · 시행 {{ law.effective_date }}</summary>
          <div class="stack">
            <a :href="law.source_url" target="_blank" rel="noopener noreferrer">국가법령정보센터 원문</a>
            <details v-for="(article, index) in law.articles" :key="index">
              <summary>제{{ article.number.split('-')[0] }}조<span v-if="article.number.includes('-')">의{{ article.number.split('-')[1] }}</span><span v-if="article.effective_date"> · 시행 {{ article.effective_date }}</span></summary>
              <pre>{{ article.content }}</pre>
            </details>
          </div>
        </details>
        <dialog ref="evidenceDialog" class="card evidence-dialog" aria-labelledby="law-evidence-title">
          <div v-if="selectedEvidence" class="stack">
            <h3 id="law-evidence-title">{{ names[selectedEvidence.name] }}</h3>
            <blockquote v-for="entry in selectedEvidence.evidence" :key="entry.source + entry.quote">
              <p>{{ entry.quote }}</p>
              <small>{{ previewLaws.find(law => law.law_id === entry.source.split('/')[0])?.name }} 제{{ entry.source.split('/')[1] }}조</small>
            </blockquote>
            <form method="dialog"><button type="submit" class="secondary">닫기</button></form>
          </div>
        </dialog>
        </div>
      </details>
      <details>
        <summary>기간별 검증본 갱신</summary>
        <form class="row" @submit.prevent="sync(syncDates)">
          <label>조회 시작일<input v-model="syncDates.start_date" type="date" :disabled="busy" required /></label>
          <label>조회 종료일<input v-model="syncDates.end_date" type="date" :min="syncDates.start_date" :disabled="busy" required /></label>
          <button class="secondary" :disabled="!canSync">선택한 기간 갱신</button>
        </form>
        <section v-if="periodLaws.length" class="stack">
          <h3>선택 기간의 공식 시행본</h3>
          <a v-for="law in periodLaws" :key="`${law.law_id}-${law.effective_date}-${law.edition}`"
            :href="law.source_url" target="_blank" rel="noopener noreferrer">{{ law.name }} · {{ law.effective_date }} 시행 원문<span v-if="law.announced_at"> · {{ law.announced_at }} 공포</span></a>
        </section>
      </details>
      <details ref="reviewDetails">
        <summary>변경 검토</summary>
        <div class="stack">
          <section v-if="data.saved_analysis" class="card stack" aria-label="현행 법령 근거 검토">
            <h3>현행 법령 근거 검토</h3>
            <p class="muted">근거와 적용 조건·예외를 검토해 의견을 남기세요. 근무표 적용에는 검증본 규칙 승인이 필요합니다.</p>
            <details>
              <summary>저장한 근거 {{ data.saved_analysis.proposal.variables.length }}개</summary>
              <div v-for="row in data.saved_analysis.proposal.variables" :key="row.name" class="stack">
                <h4>{{ names[row.name] }}<span v-if="row.value"> · {{ row.value }}</span></h4>
                <blockquote v-for="entry in row.evidence" :key="entry.source + entry.quote">{{ entry.quote }}</blockquote>
              </div>
            </details>
            <form v-if="data.saved_analysis.status === 'pending'" class="stack" @submit.prevent="decideAnalysis('approved')">
              <label>근거 검토 의견<textarea v-model.trim="analysisDecisionNote" maxlength="1000" required /></label>
              <div class="row">
                <button type="submit" :disabled="busy || !analysisDecisionNote">근거 검토 승인</button>
                <button type="button" class="secondary" :disabled="busy || !analysisDecisionNote" @click="decideAnalysis('rejected')">근거 검토 반려</button>
              </div>
            </form>
            <p v-else-if="data.saved_analysis.decided_at">
              <strong>{{ data.saved_analysis.status === 'approved' ? '근거 검토 승인 완료' : '근거 검토 반려' }}</strong>
              · 검토자 #{{ data.saved_analysis.decided_by }} · {{ new Date(data.saved_analysis.decided_at).toLocaleString('ko-KR') }} · {{ data.saved_analysis.decision_note }}
            </p>
          </section>
          <h3 v-if="data.review || data.last_success">근무표 적용 규칙 검토</h3>
          <p v-if="data.source_conflict" class="warn">같은 시행일에 다른 원문이 들어왔습니다. 저장한 원문과 신규 수집본을 비교하세요.</p>
          <p v-else-if="data.review_outdated" class="warn">새 원문을 받았습니다. 현재 제안은 이전 원문 기준입니다.</p>
          <p v-if="!data.review && data.last_success" class="muted">검토 대기 중인 규칙 제안이 없습니다.</p>
          <template v-if="data.review">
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
      <details :open="Object.values(data.approved).some(Boolean) || data.saved_analysis?.status === 'approved'">
        <summary>현재 규칙</summary>
        <div v-if="data.saved_analysis?.status === 'approved'" class="stack">
          <h3>승인된 법령 근거</h3>
          <p class="muted">근무표 적용 전 검증본 규칙 승인이 필요합니다.</p>
          <dl class="law-grid">
            <div v-for="row in data.saved_analysis.proposal.variables" :key="row.name" class="card stack">
              <dt>{{ names[row.name] }}</dt>
              <dd>{{ row.value || '원문 근거 확인' }}</dd>
            </div>
          </dl>
        </div>
        <p v-if="!Object.values(data.approved).some(Boolean) && data.saved_analysis?.status !== 'approved'" class="muted">근무표 적용 승인을 받은 규칙이 없습니다.</p>
        <div v-if="Object.values(data.approved).some(Boolean)" class="law-grid">
          <template v-for="(label, key) in names" :key="key">
            <article v-if="data.approved[key]" class="card stack">
              <h3>{{ label }}</h3>
              <div>{{ display(data.approved[key].value, data.approved[key].unit) }}</div>
              <p class="muted">{{ effective(data.approved[key]) || '시행일 별도 검토' }} · {{
                effective(data.approved[key]) > data.today ? '시행 예정' : '승인 기록'
              }} · {{ data.can_decide || !data.fresh ? '최신 버전 재검토' : data.engine_ready_types.includes(key) ? '사업장 제약 승인 후 연결 가능' : '엔진 연동 대기' }}</p>
              <small v-for="source in data.approved[key].evidence" :key="source.source + source.quote">{{ source.source }}</small>
            </article>
          </template>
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
.law-grid dt { font-weight: 700; }
.law-grid dd { margin: 0; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 42vh; overflow: auto; }
blockquote { margin: 0; padding-inline-start: 12px; border-inline-start: 3px solid var(--line); }
.evidence-row { justify-content: space-between; }
.evidence-row strong { margin-inline-end: 8px; }
.evidence-dialog { width: min(42rem, calc(100% - 2rem)); max-height: 85dvh; overflow: auto; color: inherit; }
.evidence-dialog p { white-space: pre-wrap; overflow-wrap: anywhere; }
.evidence-dialog::backdrop { background: rgb(0 0 0 / 55%); }
</style>
