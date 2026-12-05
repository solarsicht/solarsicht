import { createRouter, createWebHashHistory } from 'vue-router'

// Lazy route: the view (and its Leaflet/map dependencies) only loads when
// the user opens the app.
const SiteDetail = () => import('@/views/SiteDetail.vue')
const LoginView = () => import('@/views/LoginView.vue')
const SetupView = () => import('@/views/SetupView.vue')

const routes = [
  { path: '/', redirect: { path: '/anlage', query: { tab: 'forecast' } } },
  { path: '/login', name: 'login', component: LoginView },
  { path: '/setup', name: 'setup', component: SetupView },
  { path: '/anlage', name: 'anlage', component: SiteDetail },
  { path: '/historie', redirect: { path: '/anlage', query: { tab: 'history' } } },
  { path: '/vergleich', redirect: { path: '/anlage', query: { tab: 'compare' } } },
  { path: '/ladeplan', redirect: { path: '/anlage', query: { tab: 'charge' } } },
  { path: '/integrationen', redirect: { path: '/anlage', query: { tab: 'integrations' } } },
  { path: '/:pathMatch(.*)*', redirect: { path: '/anlage', query: { tab: 'forecast' } } },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})

router.afterEach((to) => {
  if (to.name === 'login') {
    document.title = 'Anmelden · SolarSicht'
    return
  }
  if (to.name === 'setup') {
    document.title = 'Ersteinrichtung · SolarSicht'
    return
  }
  const labels = {
    forecast: 'Prognose',
    history: 'Historie',
    compare: 'Vergleich',
    charge: 'Strompreis & Ladeplan',
    integrations: 'Integrationen',
  }
  const tab = labels[to.query.tab] || 'Prognose'
  document.title = `${tab} · SolarSicht`
})

export default router
