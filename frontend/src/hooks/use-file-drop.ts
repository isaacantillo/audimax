import { useEffect, useRef, useState } from 'react'

/**
 * Files dragged from the desktop onto one element. `drag` is 'page' while files are over the window and
 * 'target' while they are over the element. A drop that misses does nothing (by default the browser
 * would leave the app and open the file).
 */
export function useFileDrop<T extends HTMLElement>(onFiles: (files: File[]) => void, enabled = true) {
  const ref = useRef<T>(null)
  const [drag, setDrag] = useState<'page' | 'target' | null>(null)
  const latest = useRef({ onFiles, enabled })
  useEffect(() => {
    latest.current = { onFiles, enabled }
  })

  useEffect(() => {
    const hasFiles = (e: DragEvent) => !!e.dataTransfer?.types.includes('Files')
    const onTarget = (e: DragEvent) => latest.current.enabled && !!ref.current?.contains(e.target as Node)
    const over = (e: DragEvent) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      e.dataTransfer!.dropEffect = onTarget(e) ? 'copy' : 'none'
      setDrag(!latest.current.enabled ? null : onTarget(e) ? 'target' : 'page')
    }
    const leave = (e: DragEvent) => {
      if (!e.relatedTarget) setDrag(null) // left the window, not just one element for another
    }
    const drop = (e: DragEvent) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      setDrag(null)
      if (onTarget(e)) latest.current.onFiles(Array.from(e.dataTransfer!.files))
    }
    window.addEventListener('dragenter', over)
    window.addEventListener('dragover', over)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('dragenter', over)
      window.removeEventListener('dragover', over)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', drop)
    }
  }, [])

  return { ref, drag }
}
