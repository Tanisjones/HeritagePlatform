import type { RouteRecordRaw } from 'vue-router'

/**
 * V3 Fase 1B — learning routes, kept in one place and spread into
 * router/index.ts:
 *   - learningCityChildren → the `/:citySlug` shell's children (so the
 *     legacy unprefixed redirect is derived for them like any other child);
 *   - learningRoutes → unprefixed account/management pages.
 */
export const learningCityChildren: RouteRecordRaw[] = [
  {
    // In-platform player; attempts need an account (the lesson itself is
    // public or assigned — visibility enforced server-side).
    path: 'learn/plans/:id/play',
    name: 'lesson-play',
    component: () => import('../views/learning/LessonPlayerView.vue'),
    meta: { requiresAuth: true, cityScope: 'entity' },
  },
]

export const learningRoutes: RouteRecordRaw[] = [
  {
    path: '/grupos/unirse',
    name: 'group-join',
    component: () => import('../views/learning/JoinGroupView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/mis-tareas',
    name: 'my-assignments',
    component: () => import('../views/learning/MyAssignmentsView.vue'),
    meta: { requiresAuth: true },
  },
  {
    // Groups/assignments need an education author (teacher, curator, staff)
    // server-side; the client guard mirrors /teach.
    path: '/teach/grupos',
    name: 'teach-groups',
    component: () => import('../views/learning/TeacherGroupsView.vue'),
    meta: { requiresAuth: true, requiresTeacher: true },
  },
  {
    path: '/teach/tareas/:id/resultados',
    name: 'assignment-results',
    component: () => import('../views/learning/AssignmentResultsView.vue'),
    meta: { requiresAuth: true, requiresTeacher: true },
  },
]
