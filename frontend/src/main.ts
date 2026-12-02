import { createApp } from 'vue'

import App from './App.vue'
import { initTheme } from './stores/theme'
import './styles.css'

initTheme()
createApp(App).mount('#app')
