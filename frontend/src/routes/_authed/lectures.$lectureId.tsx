import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, createFileRoute, useNavigate } from '@tanstack/react-router'
import { useEffect, useRef } from 'react'

import { deleteLectureMutation, getLectureOptions, getSummaryOptions } from '@/client/@tanstack/react-query.gen'
import type { TranscriptDetails } from '@/client/types.gen'
import { ConfirmButton } from '@/components/confirm-button'
import { Markdown } from '@/components/markdown'
import { StatusBadge } from '@/components/status-badge'
import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useOriginalPlayer } from '@/hooks/use-original-player'
import { LANGUAGE_LABEL, activeIndex, fmt, isBusy } from '@/lib/format'

const TABS = ['transcript', 'summary'] as const
type Tab = (typeof TABS)[number]

export const Route = createFileRoute('/_authed/lectures/$lectureId')({
  // t: cue the recording at this second (from a search hit).
  validateSearch: (s: Record<string, unknown>): { tab?: Tab; t?: number } => {
    const t = Number(s.t)
    return {
      tab: TABS.find((x) => x === s.tab),
      t: s.t !== undefined && Number.isFinite(t) ? t : undefined,
    }
  },
  component: LectureView,
})

function LectureView() {
  const { lectureId } = Route.useParams()
  const search = Route.useSearch()
  const navigate = useNavigate({ from: Route.fullPath })
  const queryClient = useQueryClient()
  const { data: lecture, isPending } = useQuery({
    ...getLectureOptions({ path: { lecture_id: lectureId } }),
    refetchInterval: (q) => (isBusy(q.state.data?.status) ? 3000 : false),
  })

  const parts = lecture?.parts ?? []
  const original = useOriginalPlayer(parts)

  // Arrived from a search hit: cue the original recording at that moment (without playing). The seek
  // waits for the audio's metadata if it has not loaded yet.
  const cued = useRef(false)
  useEffect(() => {
    if (!lecture || cued.current || search.t === undefined) return
    cued.current = true
    original.seek(search.t, false)
  }, [lecture, search.t, original])

  const remove = useMutation({
    ...deleteLectureMutation(),
    onSuccess: async () => {
      const courseId = lecture?.course_id
      await queryClient.invalidateQueries()
      if (courseId) await navigate({ to: '/courses/$courseId', params: { courseId } })
    },
  })

  if (isPending) return <Skeleton className="h-64" />
  if (!lecture) return <p className="text-destructive">Lecture not found.</p>

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Link to="/courses/$courseId" params={{ courseId: lecture.course_id }} className="text-sm text-muted-foreground hover:underline">
          ← Course
        </Link>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold">
            {lecture.title}
            <StatusBadge status={lecture.status} />
            {lecture.language && (
              <Badge variant="outline" title={`Spoken in ${LANGUAGE_LABEL[lecture.language] ?? lecture.language}`}>
                {lecture.language.toUpperCase()}
              </Badge>
            )}
          </h1>
          <ConfirmButton label="Delete" question="Delete this lecture and its audio?" variant="destructive" onConfirm={() => remove.mutate({ path: { lecture_id: lectureId } })} />
        </div>
        {lecture.status === 'failed' && (
          <p className="rounded-md border border-destructive/40 bg-destructive/5 p-3 text-sm">
            <strong>Processing failed.</strong> {lecture.error} <Link to="/activity" className="underline">Retry from Activity</Link>.
          </p>
        )}
      </div>

      {parts.length > 0 && (
        <div className="space-y-2 rounded-md border p-3">
          <audio key={original.audioKey} {...original.props} controls className="w-full" />
          {parts.length > 1 && (
            <p className="text-xs text-muted-foreground">
              {parts.length} recordings play as one lecture. Now: part {original.partIndex + 1}.
            </p>
          )}
        </div>
      )}

      <Tabs value={search.tab ?? 'transcript'} onValueChange={(t) => void navigate({ search: (prev) => ({ ...prev, tab: t as Tab }) })}>
        <TabsList>
          <TabsTrigger value="transcript">Transcript</TabsTrigger>
          <TabsTrigger value="summary">Summary</TabsTrigger>
        </TabsList>
        <TabsContent value="transcript" className="space-y-4">
          {lecture.transcript_segments.length > 0 && <DownloadTranscript lectureId={lecture.id} english={lecture.language === 'en'} />}
          <OriginalTranscript segments={lecture.transcript_segments} time={original.time} playing={original.playing} onSeek={(t) => original.seek(t)} status={lecture.status} />
        </TabsContent>
        <TabsContent value="summary">
          <Summary lectureId={lectureId} ready={lecture.transcript_segments.length > 0} />
        </TabsContent>
      </Tabs>
    </div>
  )
}

/** The transcript scrolls in its own box, so following the audio never moves the page. */
const SCROLL_BOX = 'relative max-h-[65vh] overflow-y-auto overscroll-contain rounded-md border p-2'

/** Center `el` inside `box` (which must be its offset parent: `relative`) without scrolling anything else. */
function centerIn(box: HTMLElement | null, el: HTMLElement | null | undefined, smooth = true) {
  if (!box || !el) return
  box.scrollTo({ top: el.offsetTop - box.clientHeight / 2 + el.offsetHeight / 2, behavior: smooth ? 'smooth' : 'auto' })
}

function OriginalTranscript({
  segments,
  time,
  playing,
  onSeek,
  status,
}: {
  segments: TranscriptDetails['transcript_segments']
  time: number
  playing: boolean
  onSeek: (t: number) => void
  status: string
}) {
  const active = activeIndex(segments, time)
  const rows = useRef<(HTMLDivElement | null)[]>([])
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (playing && active >= 0) centerIn(box.current, rows.current[active])
  }, [active, playing])

  if (segments.length === 0)
    return <p className="text-muted-foreground">{isBusy(status as never) ? 'The transcript appears as soon as processing reaches it…' : 'No transcript.'}</p>
  return (
    <div ref={box} className={`${SCROLL_BOX} space-y-2`}>
      {segments.map((s, i) => (
        <div
          key={i}
          ref={(el) => {
            rows.current[i] = el
          }}
          onClick={() => onSeek(s.start)}
          className={`cursor-pointer rounded-md border p-3 transition hover:bg-accent/60 ${i === active ? 'bg-accent' : ''}`}
        >
          <div className="mb-1 text-xs text-muted-foreground">{fmt(s.start)}</div>
          <p>{s.text_original}</p>
          {s.text_translated && <p className="text-muted-foreground">{s.text_translated}</p>}
        </div>
      ))}
    </div>
  )
}

/** Plain links: the browser sends the session cookie and saves the file the server names. */
function DownloadTranscript({ lectureId, english }: { lectureId: string; english: boolean }) {
  const link = (version: 'original' | 'translation' | 'both', label: string) => (
    <a
      key={version}
      href={`/api/lectures/${lectureId}/transcript.txt?version=${version}`}
      download
      className={buttonVariants({ variant: 'outline', size: 'sm' })}
    >
      {label}
    </a>
  )
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-muted-foreground">Download as .txt:</span>
      {english ? (
        link('original', 'English')
      ) : (
        <>
          {link('original', 'German')}
          {link('translation', 'English translation')}
          {link('both', 'Both')}
        </>
      )}
    </div>
  )
}

function Summary({ lectureId, ready }: { lectureId: string; ready: boolean }) {
  const { data, isPending } = useQuery({ ...getSummaryOptions({ path: { lecture_id: lectureId } }), enabled: ready })
  if (!ready || isPending) return <p className="text-muted-foreground">The summary appears when processing finishes.</p>
  return data?.summary ? <Markdown>{data.summary}</Markdown> : <p className="text-muted-foreground">No summary yet.</p>
}
