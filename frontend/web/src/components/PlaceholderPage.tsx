import { useTranslation } from 'react-i18next'

import EmptyState from '@/components/EmptyState'

interface PlaceholderPageProps {
  title: string
  description?: string
}

/** 阶段 0 占位页：仅承载布局壳，业务内容由对应里程碑填充 */
export default function PlaceholderPage({ title, description }: PlaceholderPageProps) {
  const { t } = useTranslation()
  return (
    <div className="page-placeholder">
      <EmptyState title={title} description={description ?? t('common.underDevelopment')} />
    </div>
  )
}
