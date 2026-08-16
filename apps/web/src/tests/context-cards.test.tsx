import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ContextCards from '../components/hud/ContextCards'
import { useChatStore } from '../stores/chat'

// echarts 为 CJS 包且 jsdom 无 canvas：整模块 mock 为可控 init，返回 spy 图表实例。
// vi.mock factory 只能引用 mock* 前缀/vi.hoisted 变量，故用 vi.hoisted 托起两个句柄。
const { echartsInit, chartMock } = vi.hoisted(() => {
  const chartMock = { setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn() }
  return { echartsInit: vi.fn(() => chartMock), chartMock }
})

vi.mock('echarts', () => ({ init: echartsInit }))

/** 读取最后一次 setOption 的 series（校验图表数据源取的是哪条结果） */
function lastChartSeries(): { name: string; data: number[] }[] | undefined {
  const option = chartMock.setOption.mock.calls.at(-1)?.[0] as
    | { series?: { name: string; data: number[] }[] }
    | undefined
  return option?.series
}

describe('ContextCards · M4-5 图表数据可视化回归', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useChatStore.setState({ sessionId: 's1', messages: [], toolResults: [], streaming: false })
  })

  it('无销售结果时渲染占位文案，不初始化图表', () => {
    render(<ContextCards />)
    expect(screen.getByText('执行销售查询后，图表将在此呈现')).toBeInTheDocument()
    expect(echartsInit).not.toHaveBeenCalled()
  })

  it('截断结果：统计行走 summary 全量总额（而非 rows 求和），并渲染截断提示', () => {
    useChatStore.setState({
      toolResults: [{
        name: 'demo_sales_query',
        result: {
          rows: [
            { month: 1, product: 'A', region: '华东', units: 10, revenue: 100 },
            { month: 2, product: 'B', region: '华东', units: 20, revenue: 200 },
          ],
          summary: { total_revenue: 5_000_000, total_units: 500, count: 72 },
          truncated: true,
        },
      }],
    })
    render(<ContextCards />)
    // summary 全量总额 5,000,000，而非 rows 求和 300
    expect(screen.getByText('总计收入 ¥5,000,000 · 72 条记录')).toBeInTheDocument()
    expect(screen.getByText('数据已截断，仅显示前 2 条记录')).toBeInTheDocument()
    expect(echartsInit).toHaveBeenCalledTimes(1)
  })

  it('多次查询：统计行与图表均取最新一条结果而非首条', () => {
    useChatStore.setState({
      toolResults: [
        {
          name: 'demo_sales_query',
          result: {
            rows: [{ month: 1, product: 'A', region: '华东', units: 1, revenue: 100 }],
            summary: { total_revenue: 100, total_units: 1, count: 1 },
            truncated: false,
          },
        },
        {
          name: 'demo_sales_query',
          result: {
            rows: [{ month: 1, product: 'B', region: '华东', units: 2, revenue: 200 }],
            summary: { total_revenue: 200, total_units: 2, count: 1 },
            truncated: false,
          },
        },
      ],
    })
    render(<ContextCards />)
    expect(screen.getByText('总计收入 ¥200 · 1 条记录')).toBeInTheDocument()
    const series = lastChartSeries()
    expect(series).toHaveLength(1)
    expect(series?.[0]?.name).toBe('B') // 第二条结果的 product，而非首条的 A
    expect(series?.[0]?.data).toEqual([200])
  })

  it('非数组 rows payload 走占位分支，不初始化图表', () => {
    useChatStore.setState({
      toolResults: [{
        name: 'demo_sales_query',
        result: { rows: 'boom', summary: { total_revenue: 1, total_units: 1, count: 1 }, truncated: false },
      }],
    })
    render(<ContextCards />)
    expect(screen.getByText('执行销售查询后，图表将在此呈现')).toBeInTheDocument()
    expect(echartsInit).not.toHaveBeenCalled()
  })

  it('rows 存在但 summary 缺失（异常 payload）：不崩溃，回落占位文案', () => {
    // 回归：summary.total_revenue.toLocaleString() 曾直接解引用——summary 缺失时抛 TypeError
    useChatStore.setState({
      toolResults: [{
        name: 'demo_sales_query',
        result: {
          rows: [
            { month: 1, product: 'A', region: '华东', units: 10, revenue: 100 },
            { month: 2, product: 'B', region: '华东', units: 20, revenue: 200 },
          ],
          truncated: false,
          // 无 summary 字段：后端异常/演进中的旧缓存
        },
      }],
    })
    render(<ContextCards />)
    expect(screen.getByText('执行销售查询后，图表将在此呈现')).toBeInTheDocument()
    expect(echartsInit).not.toHaveBeenCalled()
    // 不应渲染依赖 summary 的统计行（缺失时无 "总计收入"）
    expect(screen.queryByText(/总计收入/)).not.toBeInTheDocument()
  })
})
