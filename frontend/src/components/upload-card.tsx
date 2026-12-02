import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import { useFileDrop } from '@/hooks/use-file-drop'
import { readThrough, uploadLecture } from '@/lib/upload'
import { cn } from '@/lib/utils'

// Same list as AUDIO_SUFFIXES in backend/app/routers/lectures.py.
const SUFFIXES = ['.m4a', '.mp3', '.wav', '.flac', '.ogg', '.aac', '.mp4', '.webm', '.opus', '.qta']
const isRecording = (f: File) => SUFFIXES.some((s) => f.name.toLowerCase().endsWith(s))

/** `loaded`: how much of the file has been read, 0..1. Only a fully read file can be uploaded. */
type Item = { id: number; file: File; loaded: number; failed: boolean; abort: AbortController }

export function UploadCard({ courseId }: { courseId: string }) {
  const queryClient = useQueryClient()
  const [title, setTitle] = useState('')
  const [items, setItems] = useState<Item[]>([])
  const [rejected, setRejected] = useState<string[]>([])
  const [sent, setSent] = useState(0)
  const nextId = useRef(0)

  const upload = useMutation({
    mutationFn: () => uploadLecture({ courseId, title, files: items.map((i) => i.file), onProgress: setSent }),
    onMutate: () => setSent(0),
    onSuccess: () => {
      setTitle('')
      setItems([])
      setRejected([])
      void queryClient.invalidateQueries()
    },
  })

  const patch = (id: number, change: Partial<Item>) => setItems((all) => all.map((i) => (i.id === id ? { ...i, ...change } : i)))

  const add = (files: File[]) => {
    upload.reset()
    setRejected(files.filter((f) => !isRecording(f)).map((f) => f.name))
    // Start in natural filename order (SE1_L1_2 before SE1_L1_10); the arrows change it.
    const added = files
      .filter(isRecording)
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
      .map((file): Item => ({ id: nextId.current++, file, loaded: 0, failed: false, abort: new AbortController() }))
    setItems((all) => [...all, ...added])
    for (const { id, file, abort } of added) {
      readThrough(file, (loaded) => patch(id, { loaded }), abort.signal).catch(() => patch(id, { failed: true }))
    }
  }

  const move = (i: number, by: number) =>
    setItems((all) => {
      const next = [...all]
      ;[next[i], next[i + by]] = [next[i + by], next[i]]
      return next
    })
  const remove = (item: Item) => {
    item.abort.abort()
    setItems((all) => all.filter((i) => i.id !== item.id))
  }

  // Leaving the page stops reading files nobody will upload.
  const current = useRef(items)
  useEffect(() => {
    current.current = items
  }, [items])
  useEffect(() => () => current.current.forEach((i) => i.abort.abort()), [])

  const { ref, drag } = useFileDrop<HTMLFormElement>(add, !upload.isPending)
  const ready = items.length > 0 && items.every((i) => i.loaded === 1 && !i.failed)

  return (
    <Card className={cn('transition-shadow', drag === 'target' && 'ring-2 ring-primary')}>
      <form
        ref={ref}
        className="flex h-full flex-col gap-3 px-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (ready && !upload.isPending) upload.mutate()
        }}
      >
        <h2 className="font-semibold">Upload a recording</h2>
        <Input placeholder="Title (optional: written from the content)" value={title} disabled={upload.isPending} onChange={(e) => setTitle(e.target.value)} />
        <label
          className={cn(
            'flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed border-input px-3 py-5 text-center text-sm transition-colors',
            'focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50 hover:bg-muted/50',
            drag && 'border-primary bg-muted/50',
            drag === 'target' && 'bg-muted',
            upload.isPending && 'pointer-events-none opacity-50',
          )}
        >
          <Upload className="size-5 text-muted-foreground" aria-hidden />
          {drag ? (
            <span className="font-medium">Drop the files here</span>
          ) : (
            <span>
              Drag recordings here or <span className="font-medium underline underline-offset-2">choose files</span>
            </span>
          )}
          <input
            type="file"
            multiple
            className="sr-only"
            aria-label="Choose recordings"
            accept={['audio/*', 'video/mp4', 'video/webm', ...SUFFIXES].join(',')}
            disabled={upload.isPending}
            onChange={(e) => {
              add(Array.from(e.target.files ?? []))
              e.target.value = '' // so the same file can be chosen again after removing it
            }}
          />
        </label>
        {rejected.length > 0 && <p className="text-sm break-words text-destructive">Not a supported recording: {rejected.join(', ')}</p>}
        {items.length > 0 && (
          <ol className="divide-y rounded-md border text-sm">
            {items.map((item, i) => (
              <li key={item.id} className="px-2 py-1">
                <div className="flex items-center gap-2">
                  {items.length > 1 && <span className="w-5 text-right text-muted-foreground">{i + 1}.</span>}
                  <span className="min-w-0 flex-1 truncate">{item.file.name}</span>
                  {items.length > 1 && (
                    <>
                      <Button type="button" variant="ghost" size="sm" aria-label={`Move ${item.file.name} up`} disabled={i === 0 || upload.isPending} onClick={() => move(i, -1)}>
                        ↑
                      </Button>
                      <Button type="button" variant="ghost" size="sm" aria-label={`Move ${item.file.name} down`} disabled={i === items.length - 1 || upload.isPending} onClick={() => move(i, 1)}>
                        ↓
                      </Button>
                    </>
                  )}
                  <Button type="button" variant="ghost" size="sm" aria-label={`Remove ${item.file.name}`} disabled={upload.isPending} onClick={() => remove(item)}>
                    ✕
                  </Button>
                </div>
                {item.failed ? (
                  <p className="pb-1 text-xs text-destructive">This file can't be read. Remove it and try again.</p>
                ) : (
                  item.loaded < 1 && <Progress className="pb-1" label="Loading file…" value={item.loaded} />
                )}
              </li>
            ))}
          </ol>
        )}
        <p className="text-xs text-muted-foreground">
          Audio or video. Several files of one lecture are joined into one, top to bottom: use the arrows to change the order.
        </p>
        {upload.isPending && (sent < 1 ? <Progress label="Uploading…" value={sent} /> : <Progress label="Uploaded. Saving on the server…" value={null} />)}
        {upload.isError && <p className="text-sm text-destructive">{upload.error.message}</p>}
        <Button type="submit" className="mt-auto self-start" disabled={!ready || upload.isPending}>
          {upload.isPending ? 'Uploading…' : `Upload${items.length > 1 ? ` ${items.length} files` : ''}`}
        </Button>
      </form>
    </Card>
  )
}
