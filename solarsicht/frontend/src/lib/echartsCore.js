/**
 * Modularer ECharts-Einstieg.
 *
 * Nur die tatsächlich verwendeten Charts, Komponenten und der Canvas-Renderer
 * werden registriert. `vue-echarts` importiert seine Kernfunktionen aus
 * `echarts/core`; durch den Side-Effect-Import dieses Moduls (siehe
 * BaseChart.vue) stehen sie dort zur Verfügung. Der frühere Alias auf den
 * kompletten `echarts.esm.min.mjs`-Build entfällt.
 */
import { use } from 'echarts/core'
import { BarChart, LineChart, ScatterChart } from 'echarts/charts'
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([
  BarChart,
  LineChart,
  ScatterChart,
  CanvasRenderer,
  GridComponent,
  TooltipComponent,
  AxisPointerComponent,
  LegendComponent,
  DataZoomComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TitleComponent,
])

export * from 'echarts/core'
