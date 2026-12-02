import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, createFileRoute, useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { deleteCourseMutation, getCourseOptions, listLecturesOptions } from '@/client/@tanstack/react-query.gen'
import { ConfirmButton } from '@/components/confirm-button'
import { LinkHelp } from '@/components/link-help'
import { StatusBadge } from '@/components/status-badge'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { UploadCard } from '@/components/upload-card'
import { LANGUAGE_LABEL, fmt, isBusy } from '@/lib/format'
import { importLecture } from '@/lib/upload'

export const Route = createFileRoute('/_authed/courses/$courseId')({ component: CoursePage })

function CoursePage() {
  const { courseId } = Route.useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const course = useQuery(getCourseOptions({ path: { course_id: courseId } }))
  const remove = useMutation({
    ...deleteCourseMutation(),
    onSuccess: async () => {
      await queryClient.invalidateQueries()
      await navigate({ to: '/' })
    },
  })

  const { data: lectures, isPending } = useQuery({
    ...listLecturesOptions({ path: { course_id: courseId } }),
    refetchInterval: (q) => (q.state.data?.some((l) => isBusy(l.status)) ? 3000 : false),
  })
  const [linkTitle, setLinkTitle] = useState('')
  const [url, setUrl] = useState('')
  const fromLink = useMutation({
    mutationFn: () => importLecture({ courseId, title: linkTitle, url }),
    onSuccess: () => {
      setLinkTitle('')
      setUrl('')
      void queryClient.invalidateQueries()
    },
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">{course.data?.name ?? <Skeleton className="h-8 w-60" />}</h1>
        <div className="flex items-center gap-2">
          <Link to="/live" search={{ course: courseId }} className={buttonVariants({ variant: 'outline' })}>
            Go live
          </Link>
          <ConfirmButton label="Delete course" question="Delete the course and all its lectures?" variant="destructive" onConfirm={() => remove.mutate({ path: { course_id: courseId } })} />
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <UploadCard courseId={courseId} />
        <Card>
          <form
            className="flex h-full flex-col gap-3 px-4"
            onSubmit={(e) => {
              e.preventDefault()
              fromLink.mutate()
            }}
          >
            <h2 className="flex items-center gap-2 font-semibold">
              Import from a link <LinkHelp />
            </h2>
            <Input placeholder="Title (optional: written from the content)" value={linkTitle} onChange={(e) => setLinkTitle(e.target.value)} />
            <Input type="url" placeholder="https://…/playlist.m3u8" value={url} onChange={(e) => setUrl(e.target.value)} />
            <p className="text-xs text-muted-foreground">The stream link (.m3u8, e.g. from u:stream) or a direct video/audio link, not the Moodle page. Only the audio is downloaded.</p>
            {fromLink.isError && <p className="text-sm text-destructive">{fromLink.error.message}</p>}
            <Button type="submit" className="mt-auto self-start" disabled={!url.trim() || fromLink.isPending}>
              {fromLink.isPending ? 'Importing…' : 'Import'}
            </Button>
          </form>
        </Card>
      </div>

      <div className="flex flex-col gap-2">
        {isPending && <Skeleton className="h-24" />}
        {lectures?.length === 0 && <p className="text-muted-foreground">No lectures yet. Upload a recording or import a link above.</p>}
        {lectures?.map((l) => (
          <Link key={l.id} to="/lectures/$lectureId" params={{ lectureId: l.id }} className="block">
            <Card className="transition hover:bg-accent">
              <CardHeader>
                <CardTitle className="flex flex-wrap items-center gap-2">
                  {l.title}
                  <StatusBadge status={l.status} />
                </CardTitle>
                {l.language && (
                  <CardAction>
                    <Badge variant="outline" title={`Spoken in ${LANGUAGE_LABEL[l.language] ?? l.language}`}>
                      {l.language.toUpperCase()}
                    </Badge>
                  </CardAction>
                )}
              </CardHeader>
              <CardContent className="space-y-1 text-sm text-muted-foreground">
                <div>
                  {l.date && new Date(l.date).toLocaleDateString()}
                  {l.duration_seconds > 0 && ` · ${fmt(l.duration_seconds)}`}
                </div>
                {l.summary && <p className="line-clamp-2">{l.summary.replace(/[#*_-]/g, '')}</p>}
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  )
}
