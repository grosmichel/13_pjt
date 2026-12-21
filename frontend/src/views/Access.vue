<script setup>
import WeekPattern from '../components/WeekPattern.vue'
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useStore } from '../store'
import { api, explain } from '../api'
const signup = useRoute().path === '/signup',
  router = useRouter(),
  s = useStore()
const form = ref({ username: '', password: '' }),
  busy = ref(false),
  error = ref('')
async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (signup && form.value.password !== form.value.password_confirm)
      throw Error('비밀번호 확인이 일치하지 않습니다.')
    const response = await api.post(signup ? 'auth/signup/' : 'auth/login/', form.value)
    s.user = response.data
    s.choose(null)
    await router.replace('/workplaces')
  } catch (e) {
    error.value = explain(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <main class="access">
    <div class="intro stack">
      <strong class="brand"><i></i> Shift Planner</strong>
      <h1>교대 근무표부터<br />휴가 조율까지 한곳에서</h1>
      <WeekPattern class="sample" />
    </div>
    <form class="card stack" @submit.prevent="submit">
      <h2>{{ signup ? '계정 만들기' : '로그인' }}</h2>
      <label>아이디<input v-model.trim="form.username" required autocomplete="username" /></label>
      <label v-if="signup">이메일<input type="email" v-model.trim="form.email" required /></label>
      <label
        >비밀번호<input
          type="password"
          v-model="form.password"
          :autocomplete="signup ? 'new-password' : 'current-password'"
          required
      /></label>
      <label v-if="signup"
        >비밀번호 확인<input
          type="password"
          v-model="form.password_confirm"
          autocomplete="new-password"
          required
      /></label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button :disabled="busy">{{ busy ? '처리 중…' : signup ? '회원가입' : '로그인' }}</button>
      <router-link :to="signup ? '/login' : '/signup'">{{
        signup ? '로그인으로 돌아가기' : '처음이신가요? 회원가입'
      }}</router-link>
    </form>
  </main>
</template>
<style scoped>
.access {
  background: radial-gradient(ellipse at 25% 75%, #174e93, #0b203a 70%);
  min-height: 100vh;
  display: grid;
  align-content: center;
  justify-content: center;
  grid-template-columns: minmax(0, 430px) minmax(0, 400px);
  gap: 8vw;
  padding: 30px;
}
.intro {
  color: white;
  align-self: center;
  gap: 34px;
}
.brand {
  padding: 0;
}
h1 {
  font-size: clamp(26px, 3.5vw, 46px);
  line-height: 1.35;
}
form {
  padding: 32px;
}
form h2 {
  font-size: 24px;
  margin-bottom: 4px;
}
form a {
  text-align: center;
  font-size: 14px;
}
form button {
  min-height: 46px;
  margin-top: 4px;
}
form input {
  min-height: 45px;
}
@media (max-width: 440px) {
  .access {
    padding: 20px;
    gap: 24px;
  }
  form.card {
    padding: 22px;
  }
}
@media (max-width: 740px) {
  .access {
    grid-template-columns: minmax(0, 400px);
  }
  .sample,
  h1 {
    display: none;
  }
}
</style>
