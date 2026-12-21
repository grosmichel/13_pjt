import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router } from './router'
import { useStore } from './store'
import { explain } from './api'
import './style.css'
const app = createApp(App)
app.use(createPinia())
useStore()
  .restore()
  .then(() => app.use(router).mount('#app'))
  .catch((e) => {
    document.getElementById('app').textContent = '서버에 연결할 수 없습니다. ' + explain(e)
  })
