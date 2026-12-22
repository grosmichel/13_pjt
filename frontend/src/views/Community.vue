<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useStore } from '../store'
import { api, explain, list } from '../api'
import Feedback from '../components/Feedback.vue'
const route = useRoute(),
  router = useRouter(),
  s = useStore()
const id = route.params.id,
  workplaceBoard = route.path.startsWith('/workplace-board'),
  boardPath = workplaceBoard ? '/workplace-board' : '/community',
  create = route.path === boardPath + '/create'
const listUrl = workplaceBoard ? 'workplaces/' + s.workplace.id + '/posts/' : 'posts/'
const url = listUrl + (id ? id + '/' : ''),
  comments = url + 'comments/'
const rows = ref([]),
  post = ref(null),
  draft = ref(create ? { title: '', content: '', category: 'discussion' } : null)
const reply = ref(''),
  edit = ref(null),
  busy = ref(false),
  error = ref(''),
  q = ref('')
async function run(fn) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await fn()
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
async function load() {
  if (create) return
  if (id) post.value = (await api.get(url)).data
  rows.value = await list(id ? comments : url, { q: id ? '' : q.value })
}
function save() {
  run(async () => {
    const result = await api({ url, method: create ? 'post' : 'patch', data: draft.value })
    if (create) return router.replace(boardPath + '/' + result.data.id)
    draft.value = null
    await load()
  })
}
function comment() {
  run(async () => {
    if (edit.value) await api.patch(comments + edit.value.id + '/', { content: edit.value.content })
    else {
      await api.post(comments, { content: reply.value })
      reply.value = ''
    }
    edit.value = null
    await load()
  })
}
function remove(row) {
  if (!confirm(row ? '댓글을 삭제할까요?' : '게시글과 모든 댓글을 삭제할까요?')) return
  run(async () => {
    await api.delete(row ? comments + row.id + '/' : url)
    if (!row) return router.replace(boardPath)
    edit.value = null
    await load()
  })
}
const when = (t) => new Date(t).toLocaleString('ko-KR')
onMounted(() => run(load))
</script>
<template>
  <div class="stack">
    <Feedback :busy :error />
    <router-link v-if="id || create" :to="boardPath">← 목록으로</router-link>
    <router-link v-else-if="workplaceBoard" :to="s.manager ? '/schedules' : '/my-schedule'">← {{ s.manager ? '근무표 관리' : '내 근무표' }}</router-link>
    <form v-if="draft" @submit.prevent="save" class="card stack">
      <label v-if="workplaceBoard && s.manager">게시글 유형
        <select v-model="draft.category">
          <option value="discussion">근무 소통</option>
          <option value="notice">사업장 공지</option>
        </select>
      </label>
      <label
        >제목<input
          required
          maxlength="150"
          v-model.trim="draft.title"
          placeholder="동료와 나누고 싶은 근무 경험"
      /></label>
      <label
        >내용<textarea
          rows="8"
          v-model.trim="draft.content"
          maxlength="10000"
          required
          placeholder="개인정보와 사내 기밀은 제외해 주세요."
        ></textarea>
      </label>
      <div class="row">
        <button :disabled="busy">게시글 저장</button>
        <button v-if="id" type="button" class="secondary" @click="draft = null">취소</button>
      </div>
    </form>
    <template v-else-if="post">
      <article class="card stack">
        <h2>{{ post.title }}</h2>
        <small class="muted">{{ post.author_name }} · {{ when(post.created_at) }}</small>
        <p>{{ post.content }}</p>
        <div v-if="s.user.id === post.author_id" class="row">
          <button class="secondary" @click="draft = { title: post.title, content: post.content, category: post.category }">
            글 수정
          </button>
          <button class="danger" :disabled="busy" @click="remove()">글 삭제</button>
        </div>
      </article>
      <section class="card stack">
        <h2>댓글 {{ rows.length }}</h2>
        <article v-for="r in rows" :key="r.id" class="reply stack">
          <small>{{ r.author_name }} · {{ when(r.created_at) }}</small>
          <form v-if="edit?.id === r.id" @submit.prevent="comment" class="stack">
            <textarea v-model.trim="edit.content" required maxlength="2000"></textarea>
            <div class="row">
              <button :disabled="busy">수정 저장</button
              ><button type="button" class="secondary" @click="edit = null">취소</button>
            </div>
          </form>
          <template v-else>
            <p>{{ r.content }}</p>
            <div class="row" v-if="r.author_id === s.user.id">
              <button class="secondary" @click="edit = { ...r }">댓글 수정</button>
              <button class="danger" :disabled="busy" @click="remove(r)">댓글 삭제</button>
            </div>
          </template>
        </article>
        <form v-if="!edit" @submit.prevent="comment" class="stack">
          <textarea
            aria-label="댓글"
            v-model.trim="reply"
            required
            maxlength="2000"
            placeholder="경험이나 의견을 남겨주세요."
          ></textarea>
          <div><button :disabled="busy">댓글 등록</button></div>
        </form>
      </section>
    </template>
    <section v-else-if="!id" class="card stack">
      <form class="row" @submit.prevent="run(load)">
        <input v-model.trim="q" placeholder="본문 검색" aria-label="본문 검색" />
        <button class="secondary" :disabled="busy">검색</button>
        <router-link v-if="workplaceBoard" to="/community">공개 커뮤니티</router-link>
        <router-link v-if="workplaceBoard && !s.manager" to="/datasets">근무 사례 추천</router-link>
        <button type="button" class="push" @click="router.push(boardPath + '/create')">글쓰기</button>
      </form>
      <p v-if="!rows.length && !busy" class="muted">표시할 게시글이 없습니다.</p>
      <router-link class="reply stack" v-for="r in rows" :key="r.id" :to="boardPath + '/' + r.id">
        <strong>{{ r.title }} · 댓글 {{ r.comment_count }}</strong>
        <small class="muted">{{ r.category === 'notice' ? '공지 · ' : '' }}{{ r.author_name }} · {{ when(r.created_at) }}</small>
      </router-link>
    </section>
  </div>
</template>
<style scoped>
.reply {
  border-top: 1px solid var(--line);
  padding: 16px 0;
}
p,
h2,
strong {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
input {
  max-width: 100%;
}
</style>
