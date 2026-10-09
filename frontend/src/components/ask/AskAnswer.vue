<script setup lang="ts">
/**
 * One answer of "Pregúntale al patrimonio": the streamed text (safe chat
 * formatting, no v-html) with `[[item:ID]]` markers turned into links ONLY
 * for server-verified citations (utils/askCitations.ts), then the cited
 * items as cards. Links point at the item in THIS chat's city.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useCityPath } from '@/composables/useCityPath'
import { parseChatText, type Inline } from '@/utils/chatText'
import { citedItems, splitCitations, visibleAnswer, type AnswerSegment } from '@/utils/askCitations'
import type { AskChatMessage } from '@/types/askHeritage'

const props = defineProps<{ message: AskChatMessage; citySlug: string | null }>()
const { t } = useI18n()
const { cityPathFor } = useCityPath()

const blocks = computed(() => parseChatText(visibleAnswer(props.message.content, props.message.pending)))
// While streaming nothing is verified yet: every marker stays hidden.
const verified = computed(() => (props.message.pending ? null : props.message.citations))
const cards = computed(() => citedItems(verified.value))

function segments(inline: Inline): AnswerSegment[] {
  return splitCitations(inline.text, verified.value)
}

const itemPath = (id: string) => cityPathFor(props.citySlug, `/heritage/${id}`)
</script>

<template>
  <div class="space-y-3">
    <div class="space-y-2 break-words text-gray-800" data-testid="ask-answer-text">
      <template v-for="(b, bi) in blocks" :key="bi">
        <component :is="b.kind === 'h' ? 'h3' : 'p'" v-if="b.kind === 'p' || b.kind === 'h'" :class="b.kind === 'h' ? 'font-semibold text-gray-900' : 'whitespace-pre-line'">
          <template v-for="(s, si) in b.inline" :key="si">
            <component :is="s.strong ? 'strong' : 'span'">
              <template v-for="(seg, gi) in segments(s)" :key="gi">
                <template v-if="seg.kind === 'text'">{{ seg.text }}</template>
                <RouterLink
                  v-else
                  :to="itemPath(seg.id)"
                  class="mx-0.5 inline-flex max-w-[14rem] items-baseline gap-0.5 rounded bg-primary-50 px-1.5 align-baseline text-sm font-medium text-primary-800 underline decoration-primary-300 underline-offset-2 hover:bg-primary-100"
                  data-testid="ask-cite"
                ><span aria-hidden="true">[{{ seg.n }}]</span><span class="truncate">{{ seg.title }}</span></RouterLink>
              </template>
            </component>
          </template>
        </component>
        <component :is="b.kind" v-else :class="b.kind === 'ul' ? 'list-disc pl-5 space-y-0.5' : 'list-decimal pl-5 space-y-0.5'">
          <li v-for="(item, ii) in b.items" :key="ii">
            <template v-for="(s, si) in item" :key="si">
              <component :is="s.strong ? 'strong' : 'span'">
                <template v-for="(seg, gi) in segments(s)" :key="gi">
                  <template v-if="seg.kind === 'text'">{{ seg.text }}</template>
                  <RouterLink
                    v-else
                    :to="itemPath(seg.id)"
                    class="mx-0.5 inline-flex max-w-[14rem] items-baseline gap-0.5 rounded bg-primary-50 px-1.5 text-sm font-medium text-primary-800 underline decoration-primary-300 underline-offset-2 hover:bg-primary-100"
                    data-testid="ask-cite"
                  ><span aria-hidden="true">[{{ seg.n }}]</span><span class="truncate">{{ seg.title }}</span></RouterLink>
                </template>
              </component>
            </template>
          </li>
        </component>
      </template>
    </div>

    <nav v-if="cards.length" :aria-label="t('ask.citedItems')" data-testid="ask-cards">
      <h4 class="mb-1.5 text-xs font-semibold uppercase tracking-wide text-gray-500">{{ t('ask.citedItems') }}</h4>
      <ul class="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <li v-for="(c, i) in cards" :key="c.id">
          <RouterLink
            :to="itemPath(c.id)"
            class="flex min-h-11 items-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900 hover:border-primary-300 hover:bg-primary-50"
          >
            <span class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary-100 text-xs font-semibold text-primary-800" aria-hidden="true">{{ i + 1 }}</span>
            <span class="min-w-0 flex-1 truncate font-medium">{{ c.title }}</span>
            <span class="text-primary-700" aria-hidden="true">→</span>
          </RouterLink>
        </li>
      </ul>
    </nav>
  </div>
</template>
