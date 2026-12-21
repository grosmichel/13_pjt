<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { api, list, explain } from '../api'
import { useStore } from '../store'
import Icon from '../components/Icon.vue'
import Feedback from '../components/Feedback.vue'
const s = useStore(),
  router = useRouter()
const editor = ref(null)
const sites = ref([]),
  form = ref({ headcount: 0 }),
  busy = ref(false),
  error = ref('')
onMounted(async () => {
  busy.value = true
  try {
    sites.value = await list('workplaces/')
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
})
function open(site) {
  s.choose(site)
  router.push('/dashboard')
}
function edit({ id, name, industry, headcount, work_system, revision }) {
  form.value = { id, name, industry, headcount, work_system, revision }
  editor.value.open = true
  editor.value.scrollIntoView({ block: 'center' })
}
async function save() {
  if (busy.value) return
  busy.value = true
  try {
    const { id, revision, ...fields } = form.value
    const r = id
      ? await api.patch('workplaces/' + id + '/', { ...fields, expected_revision: revision })
      : await api.post('workplaces/', fields)
    open(r.data)
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="stack">
    <Feedback :busy :error />
    <div v-if="sites.length" class="grid">
      <article class="card stack" v-for="site in sites" :key="site.id">
        <h2 class="row"><Icon name="site" />{{ site.name }}</h2>
        <p class="muted">{{ site.industry }} · {{ site.headcount }}명 · {{ site.work_system }}</p>
        <div class="row">
          <button :disabled="busy" @click="open(site)">
            {{ site.role === 'manager' ? '관리자로' : '직원으로' }} 입장
          </button>
          <button v-if="site.role === 'manager'" class="secondary" @click="edit(site)">
            정보 수정
          </button>
        </div>
      </article>
    </div>
    <p v-else-if="!busy" class="warn">
      소속 사업장이 없습니다. 관리자에게 사용자 번호 #{{ s.user.id }}를 알려주거나 사업장을
      만드세요.
    </p>
    <details ref="editor" class="card" :open="(!sites.length && !busy) || !!form.id">
      <summary>{{ form.id ? '사업장 정보 수정' : '새 사업장 만들기' }}</summary>
      <form class="stack" @submit.prevent="save">
        <div class="grid">
          <label>사업장명<input required v-model.trim="form.name" /></label>
          <label>업종<input required v-model.trim="form.industry" placeholder="제조업" /></label>
          <label
            >직원 수<input type="number" min="0" required v-model.number="form.headcount"
          /></label>
          <label
            >근무 체계<input required v-model.trim="form.work_system" placeholder="3교대"
          /></label>
        </div>
        <div class="row">
          <button :disabled="busy">{{ form.id ? '변경 저장' : '사업장 생성' }}</button><button
            type="button"
            v-if="form.id"
            class="secondary"
            @click="form = { headcount: 0 }"
          >
            취소
          </button>
        </div>
      </form>
    </details>
  </div>
</template>
