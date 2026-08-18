import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

interface DropZoneProps {
  /** 文件被接受后回调（含校验提示） */
  onFiles: (files: File[]) => void
  /** 识别中禁用上传区（BR-03） */
  busy: boolean
}

/** 拖拽上传区（JPG/PNG，≤20 张，>10MB 自动压缩提示；还原 原型图/上传识别.html） */
export default function DropZone({ onFiles, busy }: DropZoneProps) {
  const { t } = useTranslation()
  const inputRef = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList || busy) return
    const files = Array.from(fileList).filter((f) => /image\/(png|jpe?g)|\.(png|jpe?g)$/i.test(f.type) || /\.(png|jpe?g)$/i.test(f.name))
    if (files.length === 0) {
      alert(t('upload.invalidType'))
      return
    }
    const MAX = 20
    const sliced = files.slice(0, MAX)
    if (files.length > MAX) alert(t('upload.batchLimit'))
    onFiles(sliced)
  }

  return (
    <div
      className={`drop-zone ${drag ? 'drag' : ''}`}
      onClick={() => inputRef.current?.click()}
      onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); handleFiles(e.dataTransfer.files) }}
    >
      <span className="cloud">☁️</span>
      <p className="drop-tip">{t('upload.dropTip')}</p>
      <input
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg"
        multiple
        hidden
        onChange={(e) => { handleFiles(e.target.files); e.target.value = '' }}
      />
    </div>
  )
}
