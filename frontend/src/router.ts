import { createRouter, createWebHistory } from 'vue-router'
import { getToken } from '@/api/client'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/catalog' },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/catalog',
      name: 'catalog',
      component: () => import('@/views/CatalogView.vue'),
    },
    {
      path: '/catalog/:id',
      name: 'record',
      component: () => import('@/views/CatalogRecordView.vue'),
    },
    {
      path: '/patrons',
      name: 'patrons',
      component: () => import('@/views/PatronsView.vue'),
    },
    {
      path: '/patrons/:id',
      name: 'patron',
      component: () => import('@/views/PatronView.vue'),
    },
    {
      path: '/circulation',
      name: 'circulation',
      component: () => import('@/views/CirculationView.vue'),
    },
    {
      path: '/archive',
      name: 'archive',
      component: () => import('@/views/ArchiveView.vue'),
    },
    {
      path: '/archive/:id',
      name: 'archiveDocument',
      component: () => import('@/views/ArchiveDocumentView.vue'),
    },
  ],
})

// Auth-őr: a nem publikus útvonalakhoz érvényes token kell.
router.beforeEach((to) => {
  if (!to.meta.public && !getToken()) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  return true
})

export default router
