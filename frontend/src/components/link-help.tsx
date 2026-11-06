import { Dialog } from '@base-ui/react/dialog'

import { buttonVariants } from '@/components/ui/button'

const EXAMPLE = 'https://vod-01.ustream.univie.ac.at/u_stream/smil:engage-player_…_presentation.smil/playlist.m3u8'

/** The ⓘ next to "Import from a link": how to find a lecture's stream link (the Moodle page link does not work). */
export function LinkHelp() {
  return (
    <Dialog.Root>
      <Dialog.Trigger
        aria-label="How to find the stream link"
        title="How to find the stream link"
        className="inline-flex size-5 items-center justify-center rounded-full border text-xs font-semibold text-muted-foreground transition hover:bg-accent hover:text-foreground"
      >
        i
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Popup className="fixed top-1/2 left-1/2 z-50 max-h-[85dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-xl bg-background p-5 text-sm shadow-lg ring-1 ring-foreground/10">
          <Dialog.Title className="text-base font-semibold">How to find the stream link</Dialog.Title>
          <Dialog.Description className="text-muted-foreground">
            Paste the link of the video stream itself, which ends in <code>.m3u8</code>. The link of the Moodle page that shows the video (
            <code>moodle.univie.ac.at/…/view.php?id=…</code>) does not work: it needs your Moodle login.
          </Dialog.Description>
          <ol className="list-decimal space-y-2 pl-5">
            <li>On a computer, open the lecture in Moodle so the video player shows.</li>
            <li>
              Open the developer tools: in Chrome <kbd>⌥⌘I</kbd> (Windows: <kbd>F12</kbd>). In Safari first turn on <em>Settings → Advanced → Show features for web developers</em>,
              then <kbd>⌥⌘I</kbd>.
            </li>
            <li>
              Go to the <strong>Network</strong> tab and type <code>m3u8</code> in its filter box.
            </li>
            <li>Press play on the video. A <code>playlist.m3u8</code> line appears.</li>
            <li>
              Right-click it → <strong>Copy → Copy link address</strong> (Safari: <strong>Copy Link</strong>) and paste it here.
            </li>
          </ol>
          <div className="space-y-1">
            <p className="text-muted-foreground">It looks like this:</p>
            <code className="block rounded bg-muted p-2 text-xs break-all">{EXAMPLE}</code>
          </div>
          <p className="text-muted-foreground">
            u:stream links work without a login and don't expire. Only the audio is downloaded. On an iPad or phone there are no developer tools: copy the link on a computer.
          </p>
          <div className="flex justify-end">
            <Dialog.Close className={buttonVariants({ variant: 'outline', size: 'sm' })}>Close</Dialog.Close>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
