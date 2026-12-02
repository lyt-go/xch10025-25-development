import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import CrossLinks from '@/views/CrossLinks.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import GeneticTodosView from '@/views/GeneticTodosView.vue'
import LabBenchView from '@/views/LabBenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/cross-links', name: 'crossLinks', component: CrossLinks },
    { path: '/genetic_sample-todos', name: 'geneticTodos', component: GeneticTodosView },
    { path: '/lab-bench', name: 'labBench', component: LabBenchView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router