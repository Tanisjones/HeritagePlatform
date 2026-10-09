<script setup lang="ts">
import { computed } from 'vue'
import { parseSafeMarkdown, type MdSegment } from '@/utils/safeMarkdown'

/** Server markdown as elements — never v-html (see utils/safeMarkdown.ts). */
const props = withDefaults(defineProps<{ source: string; headingLevel?: 3 | 4 }>(), { headingLevel: 3 })
const blocks = computed(() => parseSafeMarkdown(props.source))
const external = (s: MdSegment) => !!s.href && !s.href.startsWith('mailto:')
</script>

<template>
  <div class="space-y-3 text-gray-800 leading-relaxed">
    <template v-for="(b, bi) in blocks" :key="bi">
      <component :is="`h${headingLevel}`" v-if="b.kind === 'h'" class="font-sans font-semibold text-gray-900 pt-1">
        <template v-for="(s, si) in b.inline" :key="si">
          <a v-if="s.href" :href="s.href" class="text-primary-700 underline" :target="external(s) ? '_blank' : undefined" :rel="external(s) ? 'noopener noreferrer' : undefined">{{ s.text }}</a>
          <component :is="s.strong ? 'strong' : 'span'" v-else>{{ s.text }}</component>
        </template>
      </component>
      <p v-else-if="b.kind === 'p'" class="whitespace-pre-line">
        <template v-for="(s, si) in b.inline" :key="si">
          <a v-if="s.href" :href="s.href" class="text-primary-700 underline" :target="external(s) ? '_blank' : undefined" :rel="external(s) ? 'noopener noreferrer' : undefined">{{ s.text }}</a>
          <component :is="s.strong ? 'strong' : 'span'" v-else>{{ s.text }}</component>
        </template>
      </p>
      <component :is="b.kind" v-else-if="'items' in b" class="pl-5 space-y-1" :class="b.kind === 'ol' ? 'list-decimal' : 'list-disc'">
        <li v-for="(item, ii) in b.items" :key="ii">
          <template v-for="(s, si) in item" :key="si">
            <a v-if="s.href" :href="s.href" class="text-primary-700 underline" :target="external(s) ? '_blank' : undefined" :rel="external(s) ? 'noopener noreferrer' : undefined">{{ s.text }}</a>
            <component :is="s.strong ? 'strong' : 'span'" v-else>{{ s.text }}</component>
          </template>
        </li>
      </component>
    </template>
  </div>
</template>
