<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'

const props = defineProps({ base: { type: String, required: true } })
const posts = ref([])
const loading = ref(true)
const unavailable = ref(false)

onMounted(async () => {
  try {
    const { data } = await api.get(props.base + 'posts/', { params: { page_size: 3 } })
    posts.value = data.results
  } catch {
    unavailable.value = true
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <section class="workplace-updates">
    <div class="row">
      <h2>근무 관련 공지와 소통</h2>
      <router-link class="push" to="/workplace-board">더 보기</router-link>
    </div>
    <p v-if="loading" class="muted" role="status">게시글을 불러오는 중입니다.</p>
    <p v-else-if="unavailable" class="muted">게시글을 불러오지 못했습니다. 더 보기에서 다시 확인하세요.</p>
    <p v-else-if="!posts.length" class="muted">등록된 사업장 게시글이 없습니다.</p>
    <ul v-else>
      <li v-for="post in posts" :key="post.id">
        <router-link :to="'/workplace-board/' + post.id">
          <strong>{{ post.title }}</strong>
          <small>{{ post.category === 'notice' ? '공지' : '근무 소통' }} · {{ post.created_at.slice(0, 10) }}</small>
        </router-link>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.workplace-updates { padding-top: 16px; border-top: 1px solid var(--line); }
.workplace-updates > p { margin-top: 8px; }
ul { padding: 0; margin: 6px 0 0; list-style: none; }
li + li { border-top: 1px solid var(--line); }
li a { display: grid; gap: 2px; padding: 9px 0; color: var(--navy); }
li a:hover { color: var(--blue); }
</style>
