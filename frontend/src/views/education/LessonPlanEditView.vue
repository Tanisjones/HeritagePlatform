<script setup lang="ts">
import { markInPlaceNavigation } from '@/composables/useRouteAnnouncer'
import { LICENSE_OPTIONS } from '@/utils/licenses'
import { computed, nextTick, onMounted, reactive, ref, useId, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useCityStore } from '@/stores/city'
import { useCityPath } from '@/composables/useCityPath'
import { lessonPlanService, aiService, curriculumService, routeService, type CurriculumSuggestion } from '@/services/api'
import { activityQuestionService, learningLookupService } from '@/services/learning'
import { toQuestionPayload, validateQuestions } from '@/utils/questionValidation'
import { useAsyncAction } from '@/composables/useAsyncAction'
import { useToast, useConfirm } from '@/composables/useDialogs'
import { useAiError } from '@/composables/useAiError'
import { useAIAvailability } from '@/services/aiAvailability'
import { extractApiError } from '@/utils/apiError'
import { unwrapResults } from '@/utils/pagination'
import type { LessonActivity, LessonActivityType, LessonPlan, LessonPlanWriteData, CurriculumStandard } from '@/types/heritage'
import type { ActivityKind, ActivityQuestion, OpenCampaign, QuestionDraftActivity } from '@/types/learning'
import AppButton from '@/components/common/AppButton.vue'
import AppInput from '@/components/common/AppInput.vue'
import ErrorBanner from '@/components/common/ErrorBanner.vue'
import BaseSpinner from '@/components/common/BaseSpinner.vue'
import AiActionButton from '@/components/common/AiActionButton.vue'
import ActivityContentPicker from '@/components/education/ActivityContentPicker.vue'
import ActivityQuestionEditor from '@/components/learning/ActivityQuestionEditor.vue'
import PackageExportDialog from '@/components/learning/PackageExportDialog.vue'
import PlanExportMenu from '@/components/learning/PlanExportMenu.vue'
import AiBadge from '@/components/ai/AiBadge.vue'
import { visualizationService } from '@/services/inquiry'
import type { Visualization } from '@/types/inquiry'

const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const cityStore = useCityStore()
const { citySegment } = useCityPath()
const toast = useToast()
const { confirm } = useConfirm()
const { applyAIError } = useAiError()
const { isAvailable: aiAvailable, refresh: refreshAi } = useAIAvailability()
const { loading, error, run } = useAsyncAction()
const saving = ref(false)
const saveError = ref<string | null>(null)
const uid = useId()

const planId = computed(() => (route.params.id ? String(route.params.id) : null))
const planCitySlug = ref<string | null>(null)
/** V3 Fase 2 provenance: drafted by the AI unit designer. */
const aiAssisted = ref(false)
const isNew = computed(() => !planId.value)
/** The plan (or the blank new one) is in the form — its city is now known. */
const planReady = ref(false)

// Stable keys for activities (unsaved ones have no id yet): the list is
// re-ordered in place, and an index key would hand one activity's DOM —
// focus included — to another.
let clientKeySeq = 0
const newClientKey = () => `new-${++clientKeySeq}`

const ACTIVITY_TYPES: LessonActivityType[] = ['hook', 'explore', 'explain', 'practice', 'assess', 'reflect']
// V3 Fase 1B: what the learner DOES (the player renders each kind).
const ACTIVITY_KINDS: ActivityKind[] = ['content', 'quiz', 'field_task', 'discussion']
const APPROACHES = ['expository', 'inquiry', 'constructivist', 'project_based', 'collaborative', 'gamified']

const form = reactive<{
  title: string
  summary: string
  subject: string
  grade_level: string
  audience: string
  curriculum_alignment: string
  pedagogical_approach: string
  license: string
  status: LessonPlan['status']
  visibility: LessonPlan['visibility']
  objectivesText: string
  activities: QuestionDraftActivity[]
  standards: string[]
  related_route: string | null
}>({
  title: '',
  summary: '',
  subject: '',
  grade_level: '',
  audience: '',
  curriculum_alignment: '',
  pedagogical_approach: '',
  license: 'CC-BY-SA-4.0',
  status: 'draft',
  visibility: 'private',
  objectivesText: '',
  activities: [],
  standards: [],
  related_route: null,
})

// P.6: curriculum-standard catalog for the multi-select.
const standardsCatalog = ref<CurriculumStandard[]>([])

// A.1 — browsable standards picker: search + subject/grade filters over the
// catalog (client-side; the whole catalog is served unpaginated).
const stdSearch = ref('')
const stdSubject = ref('')
const stdGrade = ref('')
const GRADE_ORDER = ['Preparatoria', 'Básica elemental', 'Básica media', 'Básica superior', 'Bachillerato']
const stdSubjects = computed(() =>
  [...new Set(standardsCatalog.value.map((s) => s.subject).filter(Boolean))].sort() as string[],
)
const stdGrades = computed(() =>
  ([...new Set(standardsCatalog.value.map((s) => s.grade_level).filter(Boolean))] as string[]).sort((a, b) => {
    const ia = GRADE_ORDER.indexOf(a)
    const ib = GRADE_ORDER.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b)
  }),
)
const filteredStandards = computed(() => {
  const q = stdSearch.value.trim().toLowerCase()
  return standardsCatalog.value.filter(
    (s) =>
      (!stdSubject.value || s.subject === stdSubject.value) &&
      (!stdGrade.value || s.grade_level === stdGrade.value) &&
      (!q || `${s.code} ${s.description} ${s.subject ?? ''}`.toLowerCase().includes(q)),
  )
})
const selectedStandards = computed(() => standardsCatalog.value.filter((s) => form.standards.includes(s.id)))
function toggleStandard(id: string) {
  const i = form.standards.indexOf(id)
  if (i >= 0) form.standards.splice(i, 1)
  else form.standards.push(id)
}

// A.3 — a plan can be seeded from a route (?route=<id>&title=<title>) and keeps
// a visible link to it. The title is fetched when we only have the id.
const relatedRouteTitle = ref('')
async function resolveRouteTitle() {
  if (!form.related_route || relatedRouteTitle.value) return
  try {
    relatedRouteTitle.value = String((await routeService.get(form.related_route)).data?.title ?? '')
  } catch {
    /* chip falls back to the id */
  }
}
function unlinkRoute() {
  form.related_route = null
  relatedRouteTitle.value = ''
}

function hydrate(plan: LessonPlan) {
  // The plan's own city, not the editor's browsing context: a teacher editing
  // a Tarragona plan while their persisted city is Riobamba must still get
  // Tarragona links out of this page.
  planCitySlug.value = plan.city?.slug ?? null
  aiAssisted.value = !!plan.ai_assisted
  form.title = plan.title
  form.summary = plan.summary || ''
  form.subject = plan.subject || ''
  form.grade_level = plan.grade_level || ''
  form.audience = plan.audience || ''
  form.curriculum_alignment = plan.curriculum_alignment || ''
  form.pedagogical_approach = plan.pedagogical_approach || ''
  form.license = plan.license ?? ''
  form.status = plan.status
  form.visibility = plan.visibility
  form.objectivesText = (plan.objectives || []).join('\n')
  form.standards = (plan.standards || []).slice()
  form.related_route = plan.related_route ?? null
  relatedRouteTitle.value = ''
  resolveRouteTitle()
  form.activities = (plan.activities || [])
    .slice()
    .sort((a, b) => a.order - b.order)
    .map((a) => ({
      ...a,
      kind: a.kind ?? 'content',
      campaign: a.campaign ?? null,
      visualization: a.visualization ?? null,
      _clientKey: a.id ? `id-${a.id}` : newClientKey(),
    }))
  planReady.value = true
  savedSnapshot.value = JSON.stringify(buildPayload())
  savedBankBinding.value = Object.fromEntries(
    form.activities.filter((a) => a.id).map((a) => [a.id as string, a.lom_general ?? null]),
  )
}

// --- V3 Fase 1B: activity kinds, own quizzes, field-task campaigns ---------
/** lom_general per saved activity id, as the server has it: import-bank uses
 * the SAVED binding, so the editor only offers it when they match. */
const savedBankBinding = ref<Record<string, string | null>>({})
function bankBindingSaved(a: LessonActivity): boolean {
  return !!a.id && (savedBankBinding.value[a.id] ?? null) === (a.lom_general ?? null)
}
/** Own-question editor: quiz activities, plus any activity that still has
 * questions (the player shows them and the score counts them). */
function showsQuestionEditor(a: LessonActivity): boolean {
  return a.kind === 'quiz' || (a.questions?.length ?? 0) > 0
}

// Open observation campaigns of the plan's city, for field tasks (read-only).
const campaigns = ref<OpenCampaign[]>([])
const campaignsLoaded = ref(false)
const campaignsError = ref(false)
async function loadCampaigns() {
  if (campaignsLoaded.value) return
  campaignsLoaded.value = true
  campaignsError.value = false
  try {
    campaigns.value = await learningLookupService.openCampaigns(planCitySlug.value || cityStore.activeCity?.slug)
  } catch {
    campaignsError.value = true
    campaignsLoaded.value = false
  }
}
watch(
  () => form.activities.some((a) => a.kind === 'field_task'),
  (needed) => {
    if (needed) void loadCampaigns()
  },
)
function campaignOptions(a: LessonActivity): Array<{ id: string; title: string }> {
  const options = campaigns.value.map((c) => ({ id: c.id, title: c.study_title ? `${c.title} — ${c.study_title}` : c.title }))
  // Keep a bound campaign that is no longer open selectable (and visible).
  if (a.campaign && !options.some((o) => o.id === a.campaign)) {
    options.unshift({ id: a.campaign, title: a.campaign_title || a.campaign })
  }
  return options
}
function onCampaignChange(a: LessonActivity) {
  a.campaign_title = campaigns.value.find((c) => c.id === a.campaign)?.title ?? null
}

// V3 Fase 3: public data visualizations of the plan's city an activity can
// show (the server accepts PUBLIC ones only). Loaded once, after hydrate.
const publicVisualizations = ref<Visualization[]>([])
const visualizationsLoaded = ref(false)
const visualizationsError = ref(false)
async function loadVisualizations() {
  visualizationsError.value = false
  try {
    const city = planCitySlug.value || cityStore.activeCity?.slug || null
    publicVisualizations.value = (await visualizationService.listAll({ city, visibility: 'public' })).filter(
      (v) => v.visibility === 'public' && (!v.is_study_data || v.publication_approved),
    )
  } catch {
    visualizationsError.value = true
  } finally {
    visualizationsLoaded.value = true
  }
}
function visualizationOptions(a: LessonActivity): Array<{ id: string; title: string }> {
  const options = publicVisualizations.value.map((v) => ({ id: v.id, title: v.title }))
  // Keep a bound visualization selectable even if it is not listed here.
  if (a.visualization && !options.some((o) => o.id === a.visualization)) {
    options.unshift({ id: a.visualization, title: a.visualization_title || a.visualization })
  }
  return options
}
function onVisualizationChange(a: LessonActivity) {
  a.visualization_title = publicVisualizations.value.find((v) => v.id === a.visualization)?.title ?? null
}

// B7: a plan aligns only to its own country's curricula (the API enforces it).
const planCountry = computed(() => {
  const slug = planCitySlug.value || cityStore.activeCity?.slug || null
  return cityStore.cities.find((c) => c.slug === slug)?.country ?? null
})

// Only once the plan's country is known (the plan loaded AND the city catalog
// has it): loading before that showed the browsing city's catalog first, then
// swapped it. A sequence number drops answers to superseded requests.
let standardsSeq = 0
async function loadStandards() {
  if (!planReady.value || !planCountry.value) return
  const mine = ++standardsSeq
  try {
    const data = (await curriculumService.standards({ country: planCountry.value })).data
    if (mine !== standardsSeq) return
    standardsCatalog.value = unwrapResults<CurriculumStandard>(data)
  } catch {
    if (mine === standardsSeq) standardsCatalog.value = []
  }
}
watch(
  () => (planReady.value ? planCountry.value : null),
  (next, prev) => {
    if (next && next !== prev) void loadStandards()
  },
)

// Unsaved changes: the AI alignment reads the SAVED plan, so it is offered on
// the saved version only.
const savedSnapshot = ref<string | null>(null)
const dirty = computed(() => savedSnapshot.value !== null && JSON.stringify(buildPayload()) !== savedSnapshot.value)

// B7: AI-proposed alignment (saved plans only; the teacher picks).
const alignSuggestions = ref<CurriculumSuggestion[] | null>(null)
const alignLoading = ref(false)
const alignError = ref('')
async function proposeAlignment() {
  if (!planId.value || alignLoading.value || dirty.value) return
  alignLoading.value = true
  alignError.value = ''
  try {
    const { data } = await curriculumService.align(planId.value, String(locale.value || 'es'))
    alignSuggestions.value = data.suggestions
    const known = new Set(standardsCatalog.value.map((s) => s.id))
    if (data.suggestions.some((s) => !known.has(s.id))) await loadStandards()
  } catch (err) {
    applyAIError(err, alignError)
  } finally {
    alignLoading.value = false
  }
}

async function load() {
  refreshAi()
  if (isNew.value) {
    // A.3: "start from a route" — the teach hub links here with the route id.
    const qRoute = route.query.route ? String(route.query.route) : null
    if (qRoute) {
      form.related_route = qRoute
      relatedRouteTitle.value = route.query.title ? String(route.query.title) : ''
      resolveRouteTitle()
    }
    addActivity()
    planReady.value = true // the watcher below loads the standards
    void loadVisualizations()
    return
  }
  await run(async () => {
    const res = await lessonPlanService.get(planId.value as string)
    hydrate(res.data as LessonPlan)
  })
  void loadVisualizations()
}

function addActivity() {
  form.activities.push({
    _clientKey: newClientKey(),
    order: form.activities.length,
    title: '',
    activity_type: 'explore',
    kind: 'content',
    campaign: null,
    visualization: null,
    instructions: '',
    duration_minutes: null,
    heritage_item: null,
    route: null,
    educational_resource: null,
  })
}

function removeActivity(index: number) {
  form.activities.splice(index, 1)
  reindex()
}

/** Apply a content-picker selection to an activity (single-target binding). */
function onBindingChange(
  index: number,
  payload: {
    heritage_item: string | null
    route: string | null
    educational_resource: number | null
    lom_general: string | null
    picked_title?: string | null
  },
) {
  const a = form.activities[index]
  if (!a) return
  a.heritage_item = payload.heritage_item
  a.route = payload.route
  a.educational_resource = payload.educational_resource
  a.lom_general = payload.lom_general
  // Refresh the read-only titles: the picked row's title lands on the bound
  // field so the chip is right immediately; the rest are cleared until save.
  const title = payload.picked_title ?? null
  a.heritage_item_title = payload.heritage_item ? title : null
  a.route_title = payload.route ? title : null
  a.educational_resource_title = payload.educational_resource != null ? title : null
  a.lom_general_title = payload.lom_general ? title : null
}

// --- native HTML5 drag-and-drop reorder (same approach as the route builder) ---
const dragIndex = ref<number | null>(null)
function onDragStart(index: number) {
  dragIndex.value = index
}
function onDrop(index: number) {
  if (dragIndex.value === null || dragIndex.value === index) return
  const [moved] = form.activities.splice(dragIndex.value, 1)
  if (moved) form.activities.splice(index, 0, moved)
  dragIndex.value = null
  reindex()
}
// WCAG 2.5.7: dragging must have a single-pointer/keyboard alternative.
// After a move, focus stays on the moved activity's same arrow (or the other
// one when that end is reached) and a polite message says where it went.
const moveAnnouncement = ref('')
async function moveActivity(index: number, delta: -1 | 1) {
  const target = index + delta
  if (target < 0 || target >= form.activities.length) return
  const [moved] = form.activities.splice(index, 1)
  if (!moved) return
  form.activities.splice(target, 0, moved)
  reindex()
  moveAnnouncement.value = ''
  await nextTick()
  moveAnnouncement.value = t('lessonPlans.activityMoved', { n: target + 1, m: form.activities.length })
  const card = document.querySelector<HTMLElement>(`[data-activity-key="${moved._clientKey}"]`)
  const same = card?.querySelector<HTMLButtonElement>(`[data-move="${delta < 0 ? 'up' : 'down'}"]`)
  const other = card?.querySelector<HTMLButtonElement>(`[data-move="${delta < 0 ? 'down' : 'up'}"]`)
  ;(same && !same.disabled ? same : other)?.focus()
}
function reindex() {
  form.activities.forEach((a, i) => (a.order = i))
}

const canSave = computed(() => form.title.trim().length > 0)

function buildPayload(): LessonPlanWriteData {
  const objectives = form.objectivesText
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean)
  return {
    title: form.title.trim(),
    summary: form.summary,
    subject: form.subject,
    grade_level: form.grade_level,
    audience: form.audience,
    curriculum_alignment: form.curriculum_alignment,
    pedagogical_approach: form.pedagogical_approach,
    license: form.license,
    // `status` is read-only on the write serializer — it changes only via the
    // submit/publish/archive actions, so we don't send it here.
    visibility: form.visibility,
    objectives,
    standards: form.standards,
    related_route: form.related_route ?? null,
    activities: form.activities.map((a, i) => ({
      ...(a.id ? { id: a.id } : {}),
      order: i,
      title: a.title,
      activity_type: a.activity_type,
      kind: a.kind ?? 'content',
      instructions: a.instructions || '',
      duration_minutes: a.duration_minutes ?? null,
      materials: a.materials || '',
      heritage_item: a.heritage_item ?? null,
      route: a.route ?? null,
      educational_resource: a.educational_resource ?? null,
      lom_general: a.lom_general ?? null,
      // Only field tasks feed a campaign; `questions` is read-only here.
      campaign: a.kind === 'field_task' ? (a.campaign ?? null) : null,
      visualization: a.visualization ?? null,
    })),
  }
}

async function save(): Promise<LessonPlan | null> {
  if (!canSave.value) return null
  // Question drafts are saved with the plan: block on invalid ones up front
  // (the PUT would 400 the whole list after the plan already saved).
  const invalid = form.activities.filter(
    (a) => a._questionsDirty && !validateQuestions(a._questions ?? []).valid,
  )
  if (invalid.length) {
    invalid.forEach((a) => (a._questionsShowErrors = true))
    saveError.value = t('learning.questions.fixBeforeSave')
    return null
  }
  saving.value = true
  saveError.value = null
  try {
    const payload = buildPayload()
    // Payload order = form order = the server's `order`, which is how a new
    // activity's draft finds the id it was just given.
    const drafts: Array<ActivityQuestion[] | null> = form.activities.map((a) =>
      a._questionsDirty ? (a._questions ?? []) : null,
    )
    const res = isNew.value
      ? await lessonPlanService.create(payload)
      : await lessonPlanService.update(planId.value as string, payload)
    const plan = res.data as LessonPlan
    const savedActivities = (plan.activities || []).slice().sort((a, b) => a.order - b.order)
    const failed: number[] = []
    let questionError = ''
    await Promise.all(
      drafts.map(async (draft, i) => {
        const target = savedActivities[i]
        if (!draft || !target?.id) return
        try {
          target.questions = (await activityQuestionService.replace(target.id, toQuestionPayload(draft))).data
        } catch (e) {
          failed.push(i)
          questionError = extractApiError(e, t('common.errorSaving'))
        }
      }),
    )
    if (isNew.value) {
      // Same editor, now addressed by id: not a page change for the announcer.
      markInPlaceNavigation()
      router.replace({ name: 'lesson-plan-edit', params: { id: plan.id } })
    }
    hydrate(plan)
    // Keep drafts that did not make it, still marked unsaved.
    for (const i of failed) {
      const a = form.activities[i]
      if (a) {
        a._questions = drafts[i] ?? []
        a._questionsDirty = true
      }
    }
    if (failed.length) saveError.value = `${t('learning.questions.saveFailed')} ${questionError}`.trim()
    else toast.success(t('common.saved'))
    return plan
  } catch (e: unknown) {
    saveError.value = extractApiError(e, t('common.errorSaving'))
    return null
  } finally {
    saving.value = false
  }
}

// --- AI: generate a draft that fills the editor (P.3) -----------------------
const aiLoading = ref(false)
const aiError = ref('')
async function generateWithAI() {
  const proceed =
    form.activities.length <= 1 && !form.activities.some((a) => a.title.trim())
      ? true
      : await confirm({
          title: t('lessonPlans.ai.replaceTitle'),
          message: t('lessonPlans.ai.replaceMessage'),
          confirmLabel: t('lessonPlans.ai.replaceConfirm'),
        })
  if (!proceed) return
  aiLoading.value = true
  aiError.value = ''
  try {
    const draft = await aiService.lessonPlanDraft({
      title: form.title,
      subject: form.subject,
      grade_level: form.grade_level,
      audience: form.audience,
      objectives: form.objectivesText.split('\n').map((s) => s.trim()).filter(Boolean),
    })
    if (draft.objectives?.length) form.objectivesText = draft.objectives.join('\n')
    form.activities = (draft.activities || []).map((a, i) => ({
      _clientKey: newClientKey(),
      order: i,
      title: a.title,
      activity_type: a.activity_type,
      kind: 'content' as ActivityKind,
      instructions: a.instructions || '',
      duration_minutes: a.duration_minutes ?? null,
      heritage_item: null,
      route: null,
      educational_resource: null,
      // Surface the AI's textual hint in materials so the teacher can find & bind it.
      materials: a.suggested_heritage_item_hint
        ? t('lessonPlans.ai.suggestedContent', { hint: a.suggested_heritage_item_hint })
        : '',
    }))
    toast.success(t('lessonPlans.ai.filled'))
  } catch (err) {
    applyAIError(err, aiError)
  } finally {
    aiLoading.value = false
  }
}

// --- state machine + export -------------------------------------------------
const acting = ref(false)
async function transition(kind: 'submit' | 'publish' | 'archive') {
  // Persist edits first so the transition acts on the latest content.
  const saved = await save()
  if (!saved) return
  acting.value = true
  try {
    const res = await lessonPlanService[kind](saved.id)
    hydrate(res.data as LessonPlan)
    toast.success(t(`lessonPlans.actions.${kind}Done`))
  } catch (e: unknown) {
    saveError.value = extractApiError(e, t('common.errorGeneric'))
  } finally {
    acting.value = false
  }
}

// V3 Fase 1B: standard (SCORM 2004/1.2/cmi5) + mode (LMS / LMS + study) dialog.
const exportOpen = ref(false)

// V3 Fase 4: one "Exportar" menu (SCORM dialog, CC, Moodle XML, GIFT, QTI 3,
// teacher/participant PDF). Quiz formats need at least one question.
const hasQuestions = computed(() =>
  form.activities.some((a) => (a.questions?.length ?? 0) > 0 || (a.quiz_question_count ?? 0) > 0),
)

onMounted(load)
</script>

<template>
  <div class="max-w-4xl mx-auto p-5 space-y-6">
    <div class="flex items-center justify-between gap-4 flex-wrap">
      <h1 class="text-3xl font-display font-bold text-gray-900 flex flex-wrap items-center gap-2">
        {{ isNew ? t('lessonPlans.newTitle') : t('lessonPlans.editTitle') }}
        <AiBadge v-if="aiAssisted" />
      </h1>
      <div class="flex gap-2 flex-wrap">
        <AppButton variant="ghost" @click="router.push({ name: 'lesson-plans' })">
          {{ t('common.cancel') }}
        </AppButton>
        <AppButton :loading="saving" :disabled="!canSave" @click="save">{{ t('common.save') }}</AppButton>
      </div>
    </div>

    <p
      v-if="isNew && aiAvailable"
      class="rounded-lg border border-violet-200 bg-violet-50 px-4 py-2 text-sm text-violet-950 flex flex-wrap items-center gap-2"
    >
      {{ t('ai.designer.editorHint') }}
      <router-link :to="{ name: 'unit-designer' }" class="inline-flex items-center min-h-11 font-semibold underline">
        ✦ {{ t('ai.designer.cta') }}
      </router-link>
    </p>

    <ErrorBanner :message="error" @retry="load" />
    <ErrorBanner :message="saveError" :retryable="false" dense />
    <ErrorBanner :message="aiError" :retryable="false" dense />

    <div v-if="loading" class="flex justify-center py-16">
      <BaseSpinner class="h-8 w-8 text-primary-600" />
    </div>

    <template v-else>
      <!-- Plan header -->
      <section class="bg-white rounded-lg shadow-sm p-5 space-y-4">
        <div class="flex items-start justify-between gap-3">
          <div class="flex-grow">
            <AppInput v-model="form.title" :label="t('lessonPlans.fields.title')" :placeholder="t('lessonPlans.fields.titlePlaceholder', { city: cityStore.activeCity?.name ?? 'Riobamba' })" />
          </div>
          <div class="pt-6">
            <AiActionButton
              :label="t('lessonPlans.ai.generate')"
              :loading-label="t('lessonPlans.ai.generating')"
              :loading="aiLoading"
              :available="aiAvailable"
              @click="generateWithAI"
            />
          </div>
        </div>
        <!-- A.3: plan seeded from / linked to a route -->
        <div v-if="form.related_route" class="flex items-center gap-2 text-sm flex-wrap">
          <span class="inline-flex items-center gap-1 px-2 py-1 rounded-full bg-secondary-100 text-secondary-800">
            <span class="font-medium">{{ t('lessonPlans.fields.relatedRoute') }}:</span>
            {{ relatedRouteTitle || form.related_route }}
          </span>
          <button type="button" class="min-h-11 px-2 text-xs text-red-700 hover:underline" @click="unlinkRoute">
            {{ t('lessonPlans.content.unlink') }}
          </button>
        </div>
        <div>
          <label :for="`${uid}-summary`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('lessonPlans.fields.summary') }}</label>
          <textarea :id="`${uid}-summary`" v-model="form.summary" rows="2" class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent"></textarea>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
          <AppInput v-model="form.subject" :label="t('lessonPlans.fields.subject')" />
          <AppInput v-model="form.grade_level" :label="t('lessonPlans.fields.gradeLevel')" />
          <AppInput v-model="form.audience" :label="t('lessonPlans.fields.audience')" />
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <AppInput v-model="form.curriculum_alignment" :label="t('lessonPlans.fields.curriculum')" />
          <div>
            <label :for="`${uid}-approach`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('lessonPlans.fields.approach') }}</label>
            <select :id="`${uid}-approach`" v-model="form.pedagogical_approach" class="w-full px-3 py-2 border border-gray-300 rounded-lg">
              <option value="">{{ t('lessonPlans.fields.approachNone') }}</option>
              <option v-for="a in APPROACHES" :key="a" :value="a">{{ t(`lessonPlans.approaches.${a}`) }}</option>
            </select>
          </div>
        </div>
        <div>
          <label for="lesson-license" class="block text-sm font-medium text-gray-700 mb-1">{{ t('licenses.label') }}</label>
          <select id="lesson-license" v-model="form.license" class="w-full px-3 py-2 border border-gray-300 rounded-lg">
            <option value="">{{ t('licenses.unspecified') }}</option>
            <option v-for="option in LICENSE_OPTIONS" :key="option.value" :value="option.value">
              {{ 'label' in option ? option.label : t(option.labelKey) }}
            </option>
          </select>
          <p class="mt-1 text-xs text-gray-500">{{ t('licenses.lessonHelp') }}</p>
        </div>
        <div>
          <label :for="`${uid}-objectives`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('lessonPlans.fields.objectives') }}</label>
          <textarea :id="`${uid}-objectives`" v-model="form.objectivesText" rows="3" class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent" :placeholder="t('lessonPlans.fields.objectivesPlaceholder')"></textarea>
          <p class="mt-1 text-xs text-gray-500">{{ t('lessonPlans.fields.objectivesHelp') }}</p>
        </div>

        <!-- A.1: browsable curriculum-standards picker (search + subject/grade
             filters, full descriptions — teachers must see WHAT they align to) -->
        <div v-if="standardsCatalog.length">
          <p :id="`${uid}-standards`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('lessonPlans.fields.standards') }}</p>

          <ul v-if="selectedStandards.length" class="mb-2 space-y-1">
            <li
              v-for="std in selectedStandards"
              :key="std.id"
              class="flex items-start gap-2 text-sm bg-primary-50 border border-primary-100 rounded-lg px-3 py-1.5"
            >
              <span class="font-semibold text-primary-800 whitespace-nowrap">{{ std.code }}</span>
              <span class="text-gray-700 flex-grow">{{ std.description }}</span>
              <span class="text-xs text-gray-500 whitespace-nowrap hidden md:inline">
                {{ std.subject }}<template v-if="std.grade_level"> · {{ std.grade_level }}</template>
              </span>
              <button
                type="button"
                class="hit-area text-red-700 text-xs hover:underline flex-shrink-0"
                :aria-label="`${t('lessonPlans.content.unlink')}: ${std.code}`"
                @click="toggleStandard(std.id)"
              >✕</button>
            </li>
          </ul>
          <p v-else class="text-xs text-gray-500 mb-2">{{ t('lessonPlans.standardsPicker.empty') }}</p>

          <!-- B7: the AI proposes standards from this country's catalogue. -->
          <div v-if="aiAvailable && planId" class="mb-3 rounded-lg border border-violet-200 bg-violet-50/50 p-3 space-y-2" data-testid="align-ai">
            <div class="flex flex-wrap items-center gap-2">
              <AppButton
                size="sm"
                variant="secondary"
                :loading="alignLoading"
                :disabled="alignLoading || dirty"
                :aria-describedby="`${uid}-align-saved`"
                data-testid="align-ai-button"
                @click="proposeAlignment"
              >
                {{ t('lessonPlans.standardsPicker.align') }}
              </AppButton>
              <span class="text-xs text-gray-600">{{ t('lessonPlans.standardsPicker.alignHint') }}</span>
            </div>
            <p :id="`${uid}-align-saved`" class="text-xs text-gray-700" data-testid="align-ai-saved">
              {{ dirty ? t('lessonPlans.standardsPicker.alignUnsaved') : t('lessonPlans.standardsPicker.alignSavedVersion') }}
            </p>
            <ErrorBanner :message="alignError" :retryable="false" dense />
            <p v-if="alignSuggestions && !alignSuggestions.length" class="text-sm text-gray-700" role="status">
              {{ t('lessonPlans.standardsPicker.alignNone') }}
            </p>
            <ul v-else-if="alignSuggestions" class="space-y-2" role="list" :aria-label="t('lessonPlans.standardsPicker.alignList')">
              <li v-for="s in alignSuggestions" :key="s.id" class="rounded-md bg-white border border-gray-200 p-2 text-sm">
                <div class="flex flex-wrap items-start gap-2">
                  <span class="font-semibold text-primary-800">{{ s.code }}</span>
                  <AiBadge size="xs" />
                  <span class="flex-grow text-gray-800">{{ s.description }}</span>
                  <AppButton
                    size="sm"
                    :variant="form.standards.includes(s.id) ? 'ghost' : 'secondary'"
                    :aria-pressed="form.standards.includes(s.id)"
                    @click="toggleStandard(s.id)"
                  >
                    {{ form.standards.includes(s.id) ? t('lessonPlans.standardsPicker.added') : t('lessonPlans.standardsPicker.add') }}
                  </AppButton>
                </div>
                <p v-if="s.reason" class="mt-1 text-xs text-gray-600">{{ s.reason }}</p>
              </li>
            </ul>
          </div>

          <div class="grid grid-cols-1 md:grid-cols-3 gap-2 mb-2">
            <input
              v-model="stdSearch"
              type="search"
              :aria-label="t('lessonPlans.standardsPicker.search')"
              class="min-h-11 px-3 py-1.5 border border-gray-300 rounded-lg text-sm"
              :placeholder="t('lessonPlans.standardsPicker.search')"
            />
            <select v-model="stdSubject" :aria-label="t('lessonPlans.standardsPicker.allSubjects')" class="min-h-11 px-3 py-1.5 border border-gray-300 rounded-lg text-sm">
              <option value="">{{ t('lessonPlans.standardsPicker.allSubjects') }}</option>
              <option v-for="s in stdSubjects" :key="s" :value="s">{{ s }}</option>
            </select>
            <select v-model="stdGrade" :aria-label="t('lessonPlans.standardsPicker.allGrades')" class="min-h-11 px-3 py-1.5 border border-gray-300 rounded-lg text-sm">
              <option value="">{{ t('lessonPlans.standardsPicker.allGrades') }}</option>
              <option v-for="g in stdGrades" :key="g" :value="g">{{ g }}</option>
            </select>
          </div>

          <div class="border border-gray-200 rounded-lg max-h-56 overflow-y-auto divide-y divide-gray-100">
            <button
              v-for="std in filteredStandards"
              :key="std.id"
              type="button"
              class="w-full text-left px-3 py-2 flex gap-2 items-start hover:bg-primary-50 text-sm"
              :class="form.standards.includes(std.id) ? 'bg-primary-50/70' : ''"
              :aria-pressed="form.standards.includes(std.id)"
              @click="toggleStandard(std.id)"
            >
              <!-- Visual tick only: the button carries the state (aria-pressed). -->
              <input
                type="checkbox"
                tabindex="-1"
                aria-hidden="true"
                :checked="form.standards.includes(std.id)"
                class="mt-1 pointer-events-none rounded border-gray-300 text-primary-600"
              />
              <span class="flex-grow">
                <span class="font-medium text-gray-900">{{ std.code }}</span>
                <span class="text-gray-600"> — {{ std.description }}</span>
                <span class="block text-xs text-gray-500">{{ std.subject }}<template v-if="std.grade_level"> · {{ std.grade_level }}</template></span>
              </span>
            </button>
            <div v-if="!filteredStandards.length" class="px-3 py-3 text-xs text-gray-500 text-center">
              {{ t('lessonPlans.standardsPicker.noMatch') }}
            </div>
          </div>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <span :id="`${uid}-status`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('lessonPlans.fields.status') }}</span>
            <!-- status is read-only; it changes via the submit/publish/archive buttons below -->
            <div :aria-labelledby="`${uid}-status`" role="status" class="w-full px-3 py-2 border border-gray-200 rounded-lg bg-gray-50 text-gray-700">
              {{ t(`lessonPlans.status.${form.status}`) }}
            </div>
          </div>
          <div>
            <label :for="`${uid}-visibility`" class="block text-sm font-medium text-gray-700 mb-1">{{ t('lessonPlans.fields.visibility') }}</label>
            <select :id="`${uid}-visibility`" v-model="form.visibility" class="w-full px-3 py-2 border border-gray-300 rounded-lg">
              <option v-for="v in ['private','unlisted','public']" :key="v" :value="v">{{ t(`lessonPlans.visibility.${v}`) }}</option>
            </select>
          </div>
        </div>

        <!-- state-machine + export actions -->
        <div v-if="!isNew" class="flex flex-wrap gap-2 pt-2 border-t border-gray-100">
          <AppButton size="sm" variant="secondary" :loading="acting" @click="transition('submit')">{{ t('lessonPlans.actions.submit') }}</AppButton>
          <AppButton size="sm" variant="secondary" :loading="acting" @click="transition('publish')">{{ t('lessonPlans.actions.publish') }}</AppButton>
          <AppButton size="sm" variant="ghost" :loading="acting" @click="transition('archive')">{{ t('lessonPlans.actions.archive') }}</AppButton>
          <AppButton
            size="sm"
            variant="ghost"
            class="ml-auto"
            @click="router.push({ name: 'lesson-plan-class', params: { id: planId as string, citySlug: planCitySlug || citySegment } })"
          >
            {{ t('lessonPlans.classMode.open') }}
          </AppButton>
          <PlanExportMenu
            :plan-id="planId as string"
            :plan-title="form.title"
            can-export-key
            :has-questions="hasQuestions"
            @scorm="exportOpen = true"
          />
        </div>
      </section>

      <!-- Activities (reorderable) -->
      <section class="space-y-3">
        <div class="flex items-center justify-between">
          <h2 class="text-xl font-semibold text-gray-900">{{ t('lessonPlans.activities') }}</h2>
          <AppButton size="sm" variant="secondary" @click="addActivity">{{ t('lessonPlans.addActivity') }}</AppButton>
        </div>
        <p class="text-sm text-gray-500">{{ t('lessonPlans.reorderHint') }}</p>
        <p class="sr-only" role="status" aria-live="polite" data-testid="activity-move-live">{{ moveAnnouncement }}</p>

        <div
          v-for="(activity, index) in form.activities"
          :key="activity._clientKey || activity.id || index"
          :data-activity-key="activity._clientKey"
          class="bg-white rounded-lg shadow-sm p-4 border border-gray-100"
          draggable="true"
          @dragstart="onDragStart(index)"
          @dragover.prevent
          @drop="onDrop(index)"
        >
          <div class="flex items-start gap-3">
            <div class="flex flex-col items-center gap-1">
              <div class="mt-2 cursor-move text-gray-500 select-none" :title="t('lessonPlans.dragToReorder')" aria-hidden="true">⠿</div>
              <button
                type="button"
                class="h-11 w-11 inline-flex items-center justify-center rounded-lg text-gray-600 hover:bg-gray-100 disabled:opacity-30"
                :disabled="index === 0"
                data-move="up"
                :aria-label="t('a11y.moveActivityUp', { n: index + 1 })"
                @click="moveActivity(index, -1)"
              ><span aria-hidden="true">↑</span></button>
              <button
                type="button"
                class="h-11 w-11 inline-flex items-center justify-center rounded-lg text-gray-600 hover:bg-gray-100 disabled:opacity-30"
                :disabled="index === form.activities.length - 1"
                data-move="down"
                :aria-label="t('a11y.moveActivityDown', { n: index + 1 })"
                @click="moveActivity(index, 1)"
              ><span aria-hidden="true">↓</span></button>
            </div>
            <div class="flex-grow space-y-3">
              <AppInput v-model="activity.title" :aria-label="t('lessonPlans.fields.activityTitle')" :placeholder="t('lessonPlans.fields.activityTitle')" />
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label :for="`${uid}-kind-${index}`" class="block text-xs font-medium text-gray-600 mb-0.5">
                    {{ t('learning.editor.kind') }}
                  </label>
                  <select
                    :id="`${uid}-kind-${index}`"
                    v-model="activity.kind"
                    class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
                  >
                    <option v-for="kind in ACTIVITY_KINDS" :key="kind" :value="kind">{{ t(`learning.kinds.${kind}`) }}</option>
                  </select>
                </div>
                <div>
                  <label :for="`${uid}-phase-${index}`" class="block text-xs font-medium text-gray-600 mb-0.5">
                    {{ t('learning.editor.phase') }}
                  </label>
                  <select
                    :id="`${uid}-phase-${index}`"
                    v-model="activity.activity_type"
                    class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
                  >
                    <option v-for="type in ACTIVITY_TYPES" :key="type" :value="type">{{ t(`lessonPlans.activityTypes.${type}`) }}</option>
                  </select>
                </div>
              </div>
              <textarea v-model="activity.instructions" :aria-label="t('lessonPlans.fields.instructions')" rows="2" class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-transparent" :placeholder="t('lessonPlans.fields.instructions')"></textarea>

              <!-- content picker: bind a real heritage item / route / resource / quiz -->
              <ActivityContentPicker
                :heritage-item="activity.heritage_item"
                :route="activity.route"
                :educational-resource="activity.educational_resource"
                :lom-general="activity.lom_general"
                :heritage-item-title="activity.heritage_item_title"
                :route-title="activity.route_title"
                :educational-resource-title="activity.educational_resource_title"
                :lom-general-title="activity.lom_general_title"
                @change="(p) => onBindingChange(index, p)"
              />

              <!-- V3 Fase 3: show a live public data visualization -->
              <div class="border-t border-gray-100 pt-3">
                <label :for="`${uid}-viz-${index}`" class="block text-sm font-medium text-gray-700 mb-1">
                  {{ t('inquiry.lessonEditor.visualization') }}
                </label>
                <select
                  :id="`${uid}-viz-${index}`"
                  v-model="activity.visualization"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
                  :aria-describedby="`${uid}-viz-help-${index}`"
                  @change="onVisualizationChange(activity)"
                >
                  <option :value="null">{{ t('inquiry.lessonEditor.none') }}</option>
                  <option v-for="v in visualizationOptions(activity)" :key="v.id" :value="v.id">{{ v.title }}</option>
                </select>
                <p :id="`${uid}-viz-help-${index}`" class="mt-1 text-xs text-gray-500">
                  <template v-if="visualizationsError">{{ t('inquiry.lessonEditor.loadError') }}</template>
                  <template v-else-if="visualizationsLoaded && !publicVisualizations.length">{{ t('inquiry.lessonEditor.empty') }}</template>
                  <template v-else>{{ t('inquiry.lessonEditor.help') }}</template>
                </p>
              </div>

              <!-- V3 Fase 1B: the activity's OWN quiz (copied from a bound bank
                   on demand, so editing it never rewrites the shared answer key) -->
              <div v-if="showsQuestionEditor(activity)" class="border-t border-gray-100 pt-3">
                <ActivityQuestionEditor
                  :activity="activity"
                  :bank-binding-saved="bankBindingSaved(activity)"
                  :plan-activities="form.activities"
                  :city-slug="planCitySlug || cityStore.activeCity?.slug || null"
                  @request-save="save"
                />
              </div>
              <p
                v-else-if="activity.lom_general && activity.quiz_question_count"
                class="text-xs text-gray-500 border-t border-gray-100 pt-3"
              >
                {{ t('learning.editor.bankHint') }}
              </p>

              <!-- field task: optionally feed an open observation campaign -->
              <div v-if="activity.kind === 'field_task'" class="border-t border-gray-100 pt-3">
                <label :for="`${uid}-campaign-${index}`" class="block text-sm font-medium text-gray-700 mb-1">
                  {{ t('learning.editor.campaign') }}
                </label>
                <select
                  :id="`${uid}-campaign-${index}`"
                  v-model="activity.campaign"
                  class="w-full px-3 py-2 border border-gray-300 rounded-lg min-h-[44px]"
                  :aria-describedby="`${uid}-campaign-help-${index}`"
                  @change="onCampaignChange(activity)"
                >
                  <option :value="null">{{ t('learning.editor.noCampaign') }}</option>
                  <option v-for="c in campaignOptions(activity)" :key="c.id" :value="c.id">{{ c.title }}</option>
                </select>
                <p :id="`${uid}-campaign-help-${index}`" class="mt-1 text-xs text-gray-500">
                  <template v-if="campaignsError">{{ t('learning.editor.campaignsError') }}</template>
                  <template v-else-if="campaignsLoaded && !campaigns.length">{{ t('learning.editor.noOpenCampaigns') }}</template>
                  <template v-else>{{ t('learning.editor.campaignHelp') }}</template>
                </p>
              </div>
              <p v-else-if="activity.kind === 'discussion'" class="text-xs text-gray-500">
                {{ t('learning.editor.discussionHint') }}
              </p>

              <div class="flex items-center gap-3">
                <input v-model.number="activity.duration_minutes" type="number" min="0" :aria-label="t('lessonPlans.fields.minutes')" class="w-28 min-h-11 px-3 py-1.5 border border-gray-300 rounded-lg" :placeholder="t('lessonPlans.fields.minutes')" />
                <span class="text-xs text-gray-500">{{ t('lessonPlans.fields.minutes') }}</span>
                <button type="button" class="ml-auto min-h-11 px-2 text-sm text-red-700 hover:underline" @click="removeActivity(index)">
                  {{ t('common.delete') }}
                </button>
              </div>
            </div>
          </div>
        </div>

        <div v-if="form.activities.length === 0" class="text-center text-gray-500 py-8 border border-dashed border-gray-200 rounded-lg">
          {{ t('lessonPlans.noActivities') }}
        </div>
      </section>
    </template>

    <PackageExportDialog
      v-if="planId"
      :open="exportOpen"
      :plan-id="planId"
      :plan-title="form.title"
      @close="exportOpen = false"
    />
  </div>
</template>
