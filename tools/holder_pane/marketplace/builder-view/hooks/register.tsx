// Design: tools/holder_pane/README.md#builder-view
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, RenderElement } from 'claude-code'
import type { Controls, Entry, Request, View, Window } from '../types/index'

const PANE = 'builder-view'
const SHELLS = new Set(['Bash', 'PowerShell'])
const RELEVANT = /(?:^|[\\/\s'"])work\.py['"]?\s+(?:run\s+(?:handoff|send-back|catch-up)|wait|check-in)(?=\s|$)/
const controls = atom({ plugin: 'builder-view', key: 'controls' } as const,
                      { open: [], pages: {}, everything: false } as Controls)
const answer = atom({ plugin: 'builder-view', key: 'view' } as const, null as View | null)
const readFailed = atom({ plugin: 'builder-view', key: 'read-failed' } as const, false)
const READ_ERROR = 'Could not read the builder log'
// A blocked Python read should release the queue before the next normal poll.
const READ_TIMEOUT_MS = 4000

type Engine = EngineInterface

function duration(seconds: number) {
  const whole = Math.max(0, Math.floor(seconds))
  const minutes = Math.floor(whole / 60)
  const hours = Math.floor(minutes / 60)
  return hours ? `${hours}h ${minutes % 60}m` : minutes ? `${minutes}m ${whole % 60}s` : `${whole}s`
}

function elapsed(start: string | null, end: number) {
  return start ? duration((end - Date.parse(start)) / 1000) : 'unknown'
}

function stripText(view: View | null, now: number) {
  if (!view?.strip) return view?.message || 'No builder is running'
  const strip = view.strip
  const end = strip.ended_at ? Date.parse(strip.ended_at) : now
  const change = strip.instalment ? `${strip.change} / ${strip.instalment}` : strip.change
  const bound = strip.awake_seconds_left != null && strip.lease_seconds != null
    ? ` · ${duration(strip.awake_seconds_left)} of ${duration(strip.lease_seconds)} lease left`
    : strip.limit_seconds != null ? ` of ${duration(strip.limit_seconds)} limit` : ''
  const activity = strip.completion || (strip.log_end ? `finishing (${strip.log_end})` : strip.running_step) || 'between steps'
  const others = view.others ? ` · ${view.others} other running` : ''
  const idle = view.running ? '' : `${view.message} · `
  const completed = strip.ended_at ? ` · ended ${strip.ended_at}` : ''
  return `${idle}${change} · ran ${elapsed(strip.started_at, end)}${bound} · quiet ${elapsed(strip.activity_at, end)} · ${activity}${completed}${others}`
}

type RefreshState = {
  cancel?: () => void
  timerSeconds?: number
  visibleDispatch?: string | null
  serial: Promise<void>
}

function refresh($: Engine, state: RefreshState, reopen = false) {
  async function readView() {
    const old = await read($, answer)
    const request: Request = {
      session_id: await $.session.id(),
      dispatch: old?.dispatch ?? null,
      ...await read($, controls),
    }
    const view = await readCore($, request)
    await update($, readFailed, () => !view || view.log_unavailable === true)
    if (view) {
      // A failed log read can lose step activity, but completion still comes from the run record.
      const shown = view.log_unavailable && old && old.dispatch === view.dispatch
        ? { ...view, window: old.window, strip: view.running ? old.strip : view.strip }
        : view
      await update($, answer, () => shown)
    }
    if (reopen || (view?.running && state.visibleDispatch !== view.dispatch)) {
      const shown = view ?? old
      const title = shown?.strip ? `Builder ${shown.strip.change}` : 'Builder'
      await $.ui.open({ id: PANE, title })
      state.visibleDispatch = shown?.dispatch
    }
    if (!view) return
    if (!view.running || state.timerSeconds !== view.poll_seconds) {
      state.cancel?.()
      state.cancel = undefined
      state.timerSeconds = undefined
    }
    if (view.running && !state.cancel) {
      state.timerSeconds = view.poll_seconds
      const timer = $.clock.every(view.poll_seconds * 1000, () => { void refresh($, state) })
      state.cancel = () => timer.cancel()
    }
  }
  // A slow poll cannot replace the answer to a more recent control press.
  state.serial = state.serial.then(readView).catch(() => undefined)
  return state.serial
}

async function readCore($: Engine, request: Request): Promise<View | null> {
  try {
    const ran = await $.process.run(['python', '-B', `${$.plugin.root}/core/builder_view.py`, 'view'], {
      stdin: JSON.stringify(request),
      timeoutMs: READ_TIMEOUT_MS,
    })
    if (ran.exitCode !== 0 || ran.isStdoutTruncated) return null
    return JSON.parse(ran.stdout)
  } catch {
    return null
  }
}

export const register: Register = on => {
  const state: RefreshState = { serial: Promise.resolve() }

  on('session.start', async ($, e, next) => {
    await $.command.register({ name: PANE, description: 'Show the builder log pane' })
    await refresh($, state)
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const result = await next(e)
    const input = e as { command?: string }
    if (SHELLS.has(String(e.tool)) && RELEVANT.test(input.command ?? '')) await refresh($, state)
    return result
  })

  on('command.run', { command: PANE }, async $ => {
    await refresh($, state, true)
    if (await read($, readFailed)) return { text: READ_ERROR }
    return { text: stripText(await read($, answer), await $.clock.now()) }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button, Markdown, Code } = $.ui.resolve(e)
    const view = await read($, answer)
    const failed = await read($, readFailed)
    const selected = await read($, controls)
    const heading = stripText(view, await $.clock.now())
    if (e.props.placement === 'widget' || !view?.dispatch) {
      return <Text bold>{failed ? READ_ERROR : heading}</Text>
    }

    const change = (edit: (previous: Controls) => Controls) => async () => {
      await update($, controls, edit)
      await refresh($, state)
    }
    const flip = (id: string) => change(old => ({
      ...old, open: old.open.includes(id) ? old.open.filter(key => key !== id) : [...old.open, id],
    }))

    function page(window: Window, id: string): RenderElement {
      const earlier = window.earlier
      const back = change(old => {
        const pages = { ...old.pages }
        delete pages[id]
        return { ...old, pages }
      })
      return (
        <Box flexDirection="column">
          {earlier && <Button key={`${id}:earlier`} label={`Earlier (${window.above} above)`} onPress={change(old => ({
            ...old, pages: { ...old.pages, [id]: { before: earlier } },
          }))} />}
          {window.entries.map(entry)}
          {window.after && <Button key={`${id}:latest`} label="Back to latest" onPress={back} />}
        </Box>
      )
    }

    function entry(row: Entry): RenderElement {
      if (row.kind === 'reply') {
        return <Box key={row.id} flexDirection="column">
          {row.at && <Text dimColor>{row.at}</Text>}
          {row.continued && <Text dimColor>Reply continues across pages</Text>}
          <Markdown text={row.text} />
        </Box>
      }
      if (row.kind === 'unknown') return <Text key={row.id}>{row.text}</Text>
      if (row.kind === 'thinking') {
        return <Box key={row.id} flexDirection="column">
          <Button key={row.id} plain dimColor label={`Thinking · ${row.label}`} onPress={flip(row.id)} />
          {row.open && <Markdown dimColor text={row.text} />}
        </Box>
      }
      if (row.kind === 'conversation' || row.kind === 'group') {
        return <Box key={row.id} flexDirection="column">
          {row.open === undefined ? <Text dimColor>{row.label}</Text>
            : <Button key={row.id} dimColor plain label={row.label} onPress={flip(row.id)} />}
          {row.window && <Box paddingLeft={2}>{page(row.window, row.id)}</Box>}
        </Box>
      }
      if (row.kind !== 'step') return <Text key={row.id} />
      const label = [row.tool, row.label, row.state, row.decision].filter(Boolean).join(' · ')
      return <Box key={row.id} flexDirection="column">
        <Button key={row.id} plain label={label} onPress={flip(row.id)} />
        {row.open && <Box paddingLeft={2} flexDirection="column">
          {row.command && <Code source={row.command} />}
          {row.diff && <Code source={row.diff} format={row.diff_format ?? 'source'} />}
          {row.result?.text && <Code source={row.result.text} format={row.format ?? 'source'} />}
          {row.reason && <Text>{row.reason}</Text>}
        </Box>}
        {row.children?.map(child => <Box key={child.id} paddingLeft={2}>{entry(child)}</Box>)}
      </Box>
    }

    return <Box flexDirection="column">
      <Text bold>{heading}</Text>
      {failed && <Text>{READ_ERROR}. Showing the last read.</Text>}
      {!failed && view.running && view.message && <Text>{view.message}</Text>}
      {page(view.window, 'launch')}
      <Button key="everything" label={selected.everything ? 'Close folds' : 'Show everything'} onPress={change(old => ({
        ...old, everything: !old.everything, open: [],
      }))} />
      {view.window.closed > 0 && <Text dimColor>{`${view.window.closed} folds left closed to fit`}</Text>}
    </Box>
  })
}
