import { useEffect, useRef } from 'react'
import * as echarts from 'echarts'
import { useChatStore } from '../../stores/chat'
import GlassPanel from '../common/GlassPanel'

/** 把销售工具结果渲染为 ECharts 柱状图（按产品分组的月收入） */
function SalesChart({ rows }: { rows: { month: number; product: string; revenue: number }[] }) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!ref.current) return
    const chart = echarts.init(ref.current)
    const months = [...new Set(rows.map((r) => r.month))].sort()
    const products = [...new Set(rows.map((r) => r.product))]
    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      legend: { textStyle: { color: '#67e8f9' }, top: 0 },
      grid: { left: 40, right: 10, top: 30, bottom: 25 },
      xAxis: { type: 'category', data: months.map((m) => `${m}月`), axisLine: { lineStyle: { color: '#0ea5e9' } }, axisLabel: { color: '#94a3b8' } },
      yAxis: { type: 'value', axisLabel: { color: '#94a3b8' }, splitLine: { lineStyle: { color: 'rgba(34,211,238,0.12)' } } },
      series: products.map((p) => ({
        name: p,
        type: 'bar',
        data: months.map((m) => rows.find((r) => r.month === m && r.product === p)?.revenue ?? 0),
        itemStyle: { color: '#22d3ee', borderRadius: [2, 2, 0, 0] },
      })),
    })
    const onResize = () => chart.resize()
    window.addEventListener('resize', onResize)
    return () => { window.removeEventListener('resize', onResize); chart.dispose() }
  }, [rows])

  return <div ref={ref} className="h-40 w-full" data-testid="sales-chart" />
}

export default function ContextCards() {
  const messages = useChatStore((s) => s.messages)
  const toolResults = useChatStore((s) => s.toolResults)
  const last = [...messages].reverse().find((m) => m.role === 'assistant')
  // 后端 M4-4 起 result 顶层含 truncated 字段，此处取子集类型即可（多余字段不影响）
  const salesResult = toolResults.find((t) => t.name === 'demo_sales_query')?.result as
    | { rows: { month: number; product: string; region: string; revenue: number }[] }
    | undefined
  const rows = salesResult?.rows ?? []

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto">
      <GlassPanel className="p-3">
        <div className="text-[10px] tracking-[0.3em] text-jarvis-blue">当前任务 // TASK</div>
        <p className="mt-1 text-xs text-slate-300">{(last && last.content.slice(0, 80)) || '空闲中 — 等待指令'}</p>
      </GlassPanel>
      <GlassPanel className="flex-1 p-3">
        <div className="text-[10px] tracking-[0.3em] text-jarvis-blue">上下文数据 // DATA</div>
        <div className="mt-2 space-y-2" data-testid="context-data">
          {rows.length > 0 ? (
            <>
              <SalesChart rows={rows} />
              <p className="text-[11px] text-slate-400">
                总计收入 ¥{rows.reduce((a, r) => a + r.revenue, 0).toLocaleString()} · {rows.length} 条记录
              </p>
            </>
          ) : (
            <p className="text-[11px] text-slate-400">执行销售查询后，图表将在此呈现</p>
          )}
        </div>
      </GlassPanel>
    </div>
  )
}
