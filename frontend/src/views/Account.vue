<script setup>
import { computed, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { api, explain } from '../api'
import { useStore } from '../store'
import Feedback from '../components/Feedback.vue'

const store = useStore()
const router = useRouter()
const email = ref(store.user.email)
const passwords = ref({})
const deactivatePassword = ref('')
const busy = ref(false)
const error = ref('')
const note = ref('')
const dirty = computed(() => email.value !== store.user?.email)

onBeforeRouteLeave(() =>
  !store.user || !dirty.value || window.confirm('저장하지 않은 이메일 변경을 취소할까요?'),
)

async function submit(task, success = '') {
  if (busy.value) return
  busy.value = true
  error.value = note.value = ''
  try {
    await task()
    note.value = success
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}

function saveProfile() {
  return submit(async () => {
    store.user = (await api.patch('auth/me/', { email: email.value })).data
    email.value = store.user.email
  }, '이메일을 저장했습니다.')
}

function changePassword() {
  return submit(async () => {
    await api.post('auth/password/', passwords.value)
    passwords.value = {}
  }, '비밀번호를 변경했습니다. 다른 기기에서는 다시 로그인해야 합니다.')
}

function deactivate() {
  if (!window.confirm('이 계정을 비활성화할까요?')) return
  return submit(async () => {
    await api.post('auth/deactivate/', { current_password: deactivatePassword.value })
    store.endSession('계정을 비활성화했습니다.')
    await router.replace('/login')
  })
}
</script>

<template>
  <div class="stack account-settings">
    <Feedback :busy :error :note />
    <form class="card stack" @submit.prevent="saveProfile">
      <h2>회원정보</h2>
      <p>{{ store.user.username }} · #{{ store.user.id }}</p>
      <label>이메일<input v-model.trim="email" maxlength="254" type="email" autocomplete="email" required /></label>
      <div class="row">
        <button :disabled="busy || !dirty">이메일 저장</button>
        <button type="button" class="secondary" :disabled="busy || !dirty" @click="email = store.user.email">
          변경 취소
        </button>
      </div>
    </form>
    <form class="card stack" @submit.prevent="changePassword">
      <h2>비밀번호 변경</h2>
      <label>현재 비밀번호<input v-model="passwords.current_password" type="password" autocomplete="current-password" maxlength="128" required /></label>
      <label>새 비밀번호<input v-model="passwords.password" type="password" autocomplete="new-password" maxlength="128" required /></label>
      <label>새 비밀번호 확인<input v-model="passwords.password_confirm" type="password" autocomplete="new-password" maxlength="128" required /></label>
      <div><button :disabled="busy">비밀번호 변경</button></div>
    </form>
    <form class="card stack" @submit.prevent="deactivate">
      <h2>계정 비활성화</h2>
      <p class="muted">로그인 권한이 종료됩니다. 근무 및 휴가 이력은 보존됩니다. 관리 중인 사업장이 있으면 관리자 소속을 먼저 정리해야 합니다.</p>
      <label>비활성화 확인용 비밀번호<input v-model="deactivatePassword" type="password" autocomplete="current-password" maxlength="128" required /></label>
      <div><button class="danger" :disabled="busy">계정 비활성화</button></div>
    </form>
  </div>
</template>

<style scoped>
.account-settings {
  max-width: 640px;
}
</style>
