/**
 * ECharts, tree-shaken: only the series and components the inquiry renderer
 * uses. NEVER import this module statically — VizChart loads it with a
 * dynamic `import()`, so ECharts lands in its own chunk and the main bundle
 * does not grow by it. Only `init` is exported (re-exporting the whole
 * `echarts/core` namespace would defeat tree-shaking).
 */
import { init, use } from 'echarts/core'
import { BarChart, GraphChart, LineChart, PieChart, TreemapChart } from 'echarts/charts'
import { AriaComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([
  BarChart,
  LineChart,
  PieChart,
  TreemapChart,
  GraphChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  AriaComponent,
  CanvasRenderer,
])

export const echarts = { init }
