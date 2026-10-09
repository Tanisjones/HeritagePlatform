<script setup lang="ts">
/**
 * The accessible table behind every visualization (scrolls inside on a phone).
 * With `links`, the first cell of a row is a real link to its heritage item —
 * the keyboard path to items drawn on a canvas (network nodes, map markers).
 */
import type { TableModel } from '@/utils/inquiryViz'
import TableScroller from '@/components/common/TableScroller.vue'

export interface RowLink {
  /** Router path (same-tab navigation). */
  to: string
  /** Absolute URL (embed: opens the platform in a new tab). */
  href: string
}

const props = defineProps<{
  model: TableModel
  caption: string
  /** Per row (aligned with model.rows): where its first cell links to. */
  links?: Array<RowLink | null> | null
  newTab?: boolean
}>()

const linkOf = (r: number, c: number): RowLink | null => (c === 0 ? props.links?.[r] ?? null : null)
</script>

<template>
  <TableScroller :label="props.caption">
    <table class="min-w-full text-sm" data-testid="viz-table">
      <caption class="sr-only">{{ props.caption }}</caption>
      <thead class="bg-gray-50">
        <tr>
          <th
            v-for="(col, i) in props.model.columns"
            :key="i"
            scope="col"
            class="px-3 py-2 font-semibold text-gray-700 whitespace-nowrap"
            :class="props.model.numeric.includes(i) ? 'text-right' : 'text-left'"
          >
            {{ col }}
          </th>
        </tr>
      </thead>
      <tbody class="divide-y divide-gray-100">
        <tr v-for="(row, r) in props.model.rows" :key="r">
          <component
            :is="c === 0 ? 'th' : 'td'"
            v-for="(cell, c) in row"
            :key="c"
            :scope="c === 0 ? 'row' : undefined"
            class="px-3 py-1.5 text-gray-800"
            :class="[props.model.numeric.includes(c) ? 'text-right tabular-nums whitespace-nowrap' : 'text-left', c === 0 ? 'font-normal' : '']"
          >
            <template v-if="linkOf(r, c)">
              <a
                v-if="props.newTab"
                :href="linkOf(r, c)!.href"
                target="_blank"
                rel="noopener"
                class="text-primary-700 underline"
                data-testid="viz-table-link"
              >{{ cell }}</a>
              <RouterLink v-else :to="linkOf(r, c)!.to" class="text-primary-700 underline" data-testid="viz-table-link">{{ cell }}</RouterLink>
            </template>
            <template v-else>{{ cell }}</template>
          </component>
        </tr>
      </tbody>
    </table>
  </TableScroller>
</template>
