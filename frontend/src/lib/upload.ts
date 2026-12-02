/** Multipart uploads go through plain fetch: the generated client is for JSON. */
async function post<T>(path: string, form: FormData): Promise<T> {
  const response = await fetch(path, { method: 'POST', body: form, credentials: 'include' })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : `Upload failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

/** Like `post`, but reports how much has been sent (0..1): fetch can't, XMLHttpRequest can. */
function postWithProgress<T>(path: string, form: FormData, onProgress: (sent: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', path)
    xhr.responseType = 'json'
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total)
    }
    xhr.upload.onload = () => onProgress(1)
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve(xhr.response as T)
      const detail = xhr.response?.detail
      reject(new Error(typeof detail === 'string' ? detail : `Upload failed (${xhr.status})`))
    }
    xhr.onerror = () => reject(new Error('Upload failed: the connection was lost.'))
    xhr.onabort = () => reject(new Error('Upload cancelled.'))
    xhr.send(form)
  })
}

/**
 * Read a file once from start to end without keeping it in memory. This makes sure it can be read before
 * the upload starts, and makes the system fetch a file that is still in the cloud (iCloud, OneDrive).
 */
export async function readThrough(file: File, onProgress: (loaded: number) => void, signal: AbortSignal) {
  const reader = file.stream().getReader()
  let read = 0
  let percent = 0
  while (!signal.aborted) {
    const { done, value } = await reader.read()
    if (done) return onProgress(1)
    read += value.byteLength
    const now = Math.floor((read / file.size) * 100)
    if (now > percent && now < 100) onProgress((percent = now) / 100)
  }
  await reader.cancel()
}

export function uploadLecture(args: { courseId: string; title: string; files: File[]; onProgress: (sent: number) => void }) {
  const form = new FormData()
  form.set('course_id', args.courseId)
  form.set('title', args.title)
  args.files.forEach((f) => form.append('files', f))
  return postWithProgress<{ id: string; title: string }>('/api/lectures', form, args.onProgress)
}

export function importLecture(args: { courseId: string; title: string; url: string }) {
  const form = new FormData()
  form.set('course_id', args.courseId)
  form.set('title', args.title)
  form.set('url', args.url)
  return post<{ id: string; title: string }>('/api/lectures/import', form)
}
