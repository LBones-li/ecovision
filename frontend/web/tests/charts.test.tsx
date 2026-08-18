import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import SplitBar from '@/components/charts/SplitBar'

/** 基础组件渲染（renderToStaticMarkup，node 环境，无 jsdom）。 */
describe('SplitBar', () => {
  it('按左右比例渲染双色段', () => {
    const html = renderToStaticMarkup(<SplitBar left={30} right={70} height={10} />)
    expect(html).toContain('width:30%')
  })

  it('零值不崩溃（total 兜底 1）', () => {
    const html = renderToStaticMarkup(<SplitBar left={0} right={0} />)
    expect(html).toContain('splitbar')
  })
})
