import { theme as antdTheme } from 'antd'
import { Empty } from 'antd'

interface EmptyStateProps {
  title?: string
  description?: string
}

/** 低饱和度空状态图标（验收 9：深灰描边，与暗色主题协调） */
function EmptyImage() {
  return (
    <svg width="72" height="72" viewBox="0 0 72 72" fill="none" aria-hidden="true">
      <rect
        x="10"
        y="14"
        width="52"
        height="44"
        rx="6"
        stroke="#56565F"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      <path
        d="M10 26l20 15 13-11 19 17"
        stroke="#56565F"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="25" cy="32" r="3.5" stroke="#56565F" strokeWidth="1.5" />
      <path
        d="M28 52h16M32 52v-4h8v4"
        stroke="#56565F"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

/** 统一空状态：暗色主题下低饱和插画 + 次级灰文字 */
export default function EmptyState({ title, description }: EmptyStateProps) {
  const { token } = antdTheme.useToken()
  return (
    <Empty
      image={<EmptyImage />}
      description={
        <div>
          {title && (
            <div className="empty-title" style={{ color: token.colorText }}>
              {title}
            </div>
          )}
          {description && (
            <div className="empty-desc" style={{ color: token.colorTextTertiary }}>
              {description}
            </div>
          )}
        </div>
      }
    />
  )
}
