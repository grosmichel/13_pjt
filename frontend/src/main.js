import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router } from './router'
import { useStore } from './store'
import { api, explain } from './api'
import './style.css'
const app = createApp(App)
app.use(createPinia())
const store = useStore()
store
  .restore()
  .then(() => {
    api.interceptors.request.use((config) => {
      config.sessionUser = store.user
      return config
    }, null, { synchronous: true })
    api.interceptors.response.use(undefined, (error) => {
      if (store.user && error.config?.sessionUser === store.user &&
          error.response?.data?.code === 'not_authenticated') {
        store.endSession('로그인 세션이 만료되었습니다. 다시 로그인하세요.')
        router.replace('/login')
      }
      return Promise.reject(error)
    })
    app.use(router).mount('#app')
  })
  .catch((e) => {
    document.getElementById('app').textContent = '서버에 연결할 수 없습니다. ' + explain(e)
  })
