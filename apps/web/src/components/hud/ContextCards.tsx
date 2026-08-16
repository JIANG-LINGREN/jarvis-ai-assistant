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
    // 数值排序：防御未来月份跨入 10-12 月的字典序错排
    const months = [...new Set(rows.map((r) => r.month))].sort((a, b) => a - b)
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

/** demo_sales_query 工具结果完整结构（后端 tools.py 返回：rows 截断预览 + summary 全量聚合 + truncated 标记） */
interface SalesToolResult {
  rows: { month: number; product: string; region: string; units: number; revenue: number }[]
  summary: { total_revenue: number; total_units: number; count: number }
  truncated: boolean
}

export default function ContextCards() {
  const messages = useChatStore((s) => s.messages)
  const toolResults = useChatStore((s) => s.toolResults)
  const last = [...messages].reverse().find((m) => m.role === 'assistant')
  // 取最新一条 demo_sales_query 结果：find 命中第一条，同会话二次查询后 rows 引用不变、图表会钉死在旧数据
  const salesResult = [...toolResults].reverse().find((t) => t.name === 'demo_sales_query')?.result as
    | SalesToolResult
    | undefined
  // rows 非数组守卫：异常 payload 不得击穿图表 effect
  const rows = Array.isArray(salesResult?.rows) ? salesResult.rows : []

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto">
      <GlassPanel className="p-3">
        <div className="text-[10px] tracking-[0.3em] text-jarvis-blue">当前任务 // TASK</div>
        <p className="mt-1 text-xs text-slate-300">{(last && last.content.slice(0, 80)) || '空闲中 — 等待指令'}</p>
      </GlassPanel>
      <GlassPanel className="flex-1 p-3">
        <div className="text-[10px] tracking-[0.3em] text-jarvis-blue">上下文数据 // DATA</div>
        <div className="mt-2 space-y-2" data-testid="context-data">
          {/* summary 缺失（异常 payload）不得击穿：与 rows 一样按缺失处理，回落到占位文案 */}
          {rows.length > 0 && salesResult?.summary ? (
            <>
              <SalesChart rows={rows} />
              {/* summary 为全量聚合（含被截断行），主路径必须走它；count 为全量行数，截断提示另行说明预览范围 */}
              <p className="text-[11px] text-slate-400">
                总计收入 ¥{salesResult.summary.total_revenue.toLocaleString()} · {salesResult.summary.count} 条记录
              </p>
              {salesResult.truncated && (
                <p className="mt-1 text-[10px] text-amber-400/80">数据已截断，仅显示前 {salesResult.rows.length} 条记录</p>
              )}
            </>
          ) : (
            <p className="text-[11px] text-slate-400">执行销售查询后，图表将在此呈现</p>
          )}
        </div>
      </GlassPanel>
    </div>
  )
}
