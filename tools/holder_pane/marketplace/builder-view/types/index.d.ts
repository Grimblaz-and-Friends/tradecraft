// Design: tools/holder_pane/README.md#builder-view

export type Controls = {
  open: string[]
  pages: Record<string, { before: string }>
  everything: boolean
}

export type Request = Controls & { session_id: string; dispatch: string | null }

export type Window = {
  entries: Entry[]
  above: number
  after: boolean
  earlier: string | null
  closed: number
}

export type EntryBase = { id: string; at?: string | null }
export type Entry =
  | (EntryBase & { kind: 'reply' | 'unknown'; text: string; continued?: boolean })
  | (EntryBase & { kind: 'thinking'; text: string; label: string; open: boolean })
  | (EntryBase & { kind: 'group' | 'conversation'; label: string; open?: boolean; window?: Window })
  | (EntryBase & {
      kind: 'step'
      tool: string
      label: string
      state: string
      decision: string
      open: boolean
      command?: string
      diff?: string
      diff_format?: 'diff'
      reason?: string
      result?: { lines: number; text: string; failed: boolean }
      format?: 'diff'
      children?: Entry[]
    })

export type Strip = {
  change: string
  instalment: string | null
  started_at: string | null
  activity_at: string | null
  ended_at: string | null
  running_step: string | null
  completion: string | null
  log_end: string | null
  awake_seconds_left: number | null
  lease_seconds: number | null
  limit_seconds: number | null
}

export type View = {
  dispatch: string | null
  running: boolean
  poll_seconds: number
  others: number
  message: string
  log_unavailable?: true
  strip: Strip | null
  window: Window
}

declare module 'claude-code' {
  interface PluginState {
    'builder-view': {
      controls: Controls
      view: View | null
      'read-failed': boolean
    }
  }
}
