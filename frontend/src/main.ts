import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { i18n, currentLocale } from './i18n'
import './style.css'

document.documentElement.setAttribute('lang', currentLocale())

createApp(App).use(createPinia()).use(router).use(i18n).mount('#app')
