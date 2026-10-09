<script setup lang="ts">
/** The accessible table behind every visualization (scrolls inside on a phone). */
import type { TableModel } from '@/utils/inquiryViz'
import TableScroller from '@/components/common/TableScroller.vue'

const props = defineProps<{ model: TableModel; caption: string }>()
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
            {{ cell }}
          </component>
        </tr>
      </tbody>
    </table>
  </TableScroller>
</template>
