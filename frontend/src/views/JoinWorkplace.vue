<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, explain } from '../api'
import { useStore } from '../store'
import Feedback from '../components/Feedback.vue'

const route = useRoute()
const router = useRouter()
const store = useStore()
const savedToken = 'shift.invitation'
const token = ref(route.hash.slice(1) || sessionStorage.getItem(savedToken) || '')
const busy = ref(false)
const error = ref('')

if (route.hash) {
  sessionStorage.setItem(savedToken, token.value)
  router.replace({ path: '/join' })
}

async function accept() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const { data } = await api.post('auth/invitations/accept/', { token: token.value.trim() })
    sessionStorage.removeItem(savedToken)
    store.choose(data)
    await router.replace(data.role === 'manager' ? '/dashboard' : '/my-schedule')
  } catch (cause) {
    error.value = explain(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="join stack">
    <h1 v-if="!store.user">사업장 초대</h1>
    <section v-if="!store.user" class="card stack">
      <p>초대받은 이메일 주소를 등록한 계정으로 로그인하거나 새로 가입하세요.</p>
      <div class="row">
        <router-link class="button" :to="{ path: '/login', query: { next: 'join' } }">로그인</router-link>
        <router-link :to="{ path: '/signup', query: { next: 'join' } }">직원 계정 만들기</router-link>
      </div>
    </section>
    <form v-else class="card stack" @submit.prevent="accept">
      <Feedback :busy :error />
      <p>로그인한 이메일 {{ store.user.email || '미등록' }}</p>
      <p v-if="token" class="muted">초대를 수락하면 연결된 사업장의 직원 화면이 열립니다.</p>
      <p v-else class="muted">관리자에게 받은 이메일의 초대 링크를 여세요. 링크의 초대 코드를 붙여넣을 수도 있습니다.</p>
      <label>초대 코드<input v-model="token" maxlength="2048" autocomplete="off" /></label>
      <div><button :disabled="busy || !token.trim()">초대 수락</button></div>
    </form>
  </div>
</template>

<style scoped>
.join {
  max-width: 620px;
  padding: 18px;
  margin-inline: auto;
}
</style>
