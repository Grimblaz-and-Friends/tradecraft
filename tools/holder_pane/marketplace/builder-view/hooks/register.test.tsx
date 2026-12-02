// Design: tools/holder_pane/README.md#builder-view
import { expect, mock, test } from 'claude-code/testing'
import type { On, SessionStartInput } from 'claude-code'
import type { Request, View } from '../types/index'
import fixtures from './fixtures'

const cases = fixtures.cases as Record<string, { request: Request; answer: View }>
const ids = fixtures.ids
const now = Date.parse('2026-12-01T19:20:00+00:00')
const start = { cwd: 'D:/checkout', surface: null } as SessionStartInput

function world(on: On, initial: string, session = 'holder') {
  const clock = mock.clock(on, { now })
  const seen = { calls: 0, opened: 0, next: initial, fail: false, logUnavailable: false }
  on('session.start', ($, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: session }))
  on('command.register', ($, e) => ({ value: { command: e.name } }))
  on('ui.open', () => {
    seen.opened++
    return { value: { isPlaced: true } }
  })
  on('tool.call', { tool: 'Bash' }, () => ({ result: {}, text: 'done' }))
  on('process.run', ($, e) => {
    seen.calls++
    expect(e.argv[0]).toBe('python')
    expect(e.argv[1]).toBe('-B')
    expect(String(e.argv[2]).endsWith('/core/builder_view.py')).toBe(true)
    expect(e.argv[3]).toBe('view')
    if (seen.fail) {
      return { value: { exitCode: 1, stdout: '', stderr: 'failed',
                        isStdoutTruncated: false, isStderrTruncated: false } }
    }
    const selected = cases[seen.next === 'ended' ? 'latest' : seen.next]
    if (!selected) throw new Error(`Unknown fixture ${seen.next}`)
    const input = e.init?.stdin
    if (typeof input !== 'string') throw new Error('Expected the core request on stdin')
    expect(JSON.parse(input)).toEqual(selected.request)
    const view = seen.next === 'ended' ? { ...selected.answer, running: false } : selected.answer
    if (seen.logUnavailable) {
      return { value: { exitCode: 0, stdout: JSON.stringify({ ...view, log_unavailable: true,
                        window: { ...view.window, entries: [] } }), stderr: '',
                        isStdoutTruncated: false, isStderrTruncated: false } }
    }
    return { value: { exitCode: 0, stdout: JSON.stringify(view), stderr: '',
                      isStdoutTruncated: false, isStderrTruncated: false } }
  })
  return Object.assign(seen, { clock })
}

test('a holder sees native markdown, folded steps, thinking and reads', async ($, on) => {
  const seen = world(on, 'initial')
  await $.session.start(start)
  const ui = await $.ui.mount({ plugin: 'builder-view', surface: 'desktop', component: 'Pane',
                               requestId: 'builder-view', props: {} } as any)
  expect((await ui.findAll({ type: 'Text' }))[0]?.text).toContain('#1042 / pane')
  expect(await ui.find({ type: 'Markdown', text: /builder reply/ })).toBeDefined()
  expect(await ui.find({ type: 'Code', text: /The result is visible/ })).toBeUndefined()
  expect(await ui.find({ type: 'Button', text: /3 reads and searches/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', text: /one.py/ })).toBeUndefined()
  expect(await ui.find({ type: 'Markdown', text: /Additional reasoning/ })).toBeUndefined()
  expect(await ui.findAll({ type: 'Input' })).toHaveLength(0)

  seen.next = 'step'
  await ui.press({ key: ids.step })
  expect(await ui.find({ type: 'Code', text: /The result is visible/ })).toBeDefined()
  seen.next = 'latest'
  await ui.press({ key: ids.step })
  seen.next = 'thinking'
  await ui.press({ key: ids.thinking })
  expect(await ui.find({ type: 'Markdown', text: /Additional reasoning/ })).toBeDefined()
  seen.next = 'latest'
  await ui.press({ key: ids.thinking })
  seen.next = 'reads'
  await ui.press({ key: ids.reads })
  for (const name of ['one.py', 'two', 'three']) {
    expect(await ui.find({ type: 'Button', text: new RegExp(name) })).toBeDefined()
  }
  seen.next = 'everything'
  await ui.press({ key: 'everything' })
  expect(await ui.find({ type: 'Code', text: /The result is visible/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /Check latest reply/ })).toBeDefined()
  expect(await ui.findAll({ type: 'Input' })).toHaveLength(0)
  await ui.unmount()
})

test('builder and check earlier controls send distinct cursors and return to latest', async ($, on) => {
  const seen = world(on, 'initial')
  await $.session.start(start)
  const ui = await $.ui.mount({ plugin: 'builder-view', surface: 'desktop', component: 'Pane',
                               requestId: 'builder-view', props: {} } as any)
  expect(await ui.find({ type: 'Button', key: 'launch:earlier', text: /Earlier \(5 above\)/ })).toBeDefined()
  seen.next = 'earlier'
  await ui.press({ key: 'launch:earlier' })
  expect(await ui.find({ type: 'Markdown', text: /Earlier reply 0/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'launch:latest' })).toBeDefined()
  seen.next = 'latest'
  await ui.press({ key: 'launch:latest' })
  expect(await ui.find({ type: 'Markdown', text: /builder reply/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: ids.check, text: /cold-reader/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /Check latest reply/ })).toBeUndefined()
  seen.next = 'check'
  await ui.press({ key: ids.check })
  expect(await ui.find({ type: 'Markdown', text: /Check latest reply/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: `${ids.check}:earlier` })).toBeDefined()
  seen.next = 'check_earlier'
  await ui.press({ key: `${ids.check}:earlier` })
  expect(await ui.find({ type: 'Markdown', text: /Check earlier 1/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: `${ids.check}:latest` })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'launch:latest' })).toBeUndefined()
  seen.next = 'check_latest'
  await ui.press({ key: `${ids.check}:latest` })
  expect(await ui.find({ type: 'Markdown', text: /Check latest reply/ })).toBeDefined()
  expect(await ui.findAll({ type: 'Input' })).toHaveLength(0)
  await ui.unmount()
})

test('idle sessions only read at start, relevant tool calls and the explicit command', async ($, on) => {
  const seen = world(on, 'idle', 'idle')
  await $.session.start(start)
  await seen.clock.advance(60_000)
  await $.tool.call({ tool: 'Bash', command: 'git status' } as any)
  expect(seen.calls).toBe(1)
  expect(seen.opened).toBe(0)
  await $.tool.call({ tool: 'Bash', command: 'python -B lib/work.py run handoff --issue 1042' } as any)
  expect(seen.calls).toBe(2)
  await $.command.run({ command: 'builder-view', args: '' } as any)
  expect(seen.calls).toBe(3)
  expect(seen.opened).toBe(1)
})

test('the live interval comes from the core, the pane opens once and the timer stops at the final read', async ($, on) => {
  const seen = world(on, 'initial')
  await $.session.start(start)
  expect(seen.calls).toBe(1)
  expect(seen.opened).toBe(1)
  const interval = fixtures.cases.initial.answer.poll_seconds * 1000
  seen.next = 'latest'
  await seen.clock.advance(interval - 1)
  expect(seen.calls).toBe(1)
  await seen.clock.advance(1)
  await seen.clock.settle()
  expect(seen.calls).toBe(2)
  expect(seen.opened).toBe(1)
  seen.next = 'ended'
  await seen.clock.advance(interval)
  await seen.clock.settle()
  expect(seen.calls).toBe(3)
  await seen.clock.advance(5 * interval)
  expect(seen.calls).toBe(3)
})

test('a failed explicit read shows an error and a later failed poll keeps the last drawing', async ($, on) => {
  const seen = world(on, 'initial')
  seen.fail = true
  await $.session.start(start)
  expect(seen.opened).toBe(0)
  const result = await $.command.run({ command: 'builder-view', args: '' } as any)
  expect(result.text).toContain('Could not read the builder log')
  expect(seen.opened).toBe(1)
  const ui = await $.ui.mount({ plugin: 'builder-view', surface: 'desktop', component: 'Pane',
                               requestId: 'builder-view', props: {} } as any)
  expect(await ui.find({ type: 'Text', text: /Could not read the builder log/ })).toBeDefined()
  seen.fail = false
  await $.command.run({ command: 'builder-view', args: '' } as any)
  expect(await ui.find({ type: 'Markdown', text: /builder reply/ })).toBeDefined()
  seen.next = 'latest'
  seen.fail = true
  const interval = fixtures.cases.initial.answer.poll_seconds * 1000
  await seen.clock.advance(interval)
  await seen.clock.settle()
  expect(await ui.find({ type: 'Text', text: /Could not read the builder log/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /builder reply/ })).toBeDefined()
  seen.fail = false
  await seen.clock.advance(interval)
  await seen.clock.settle()
  expect(await ui.find({ type: 'Text', text: /Could not read the builder log/ })).toBeUndefined()
  seen.logUnavailable = true
  await seen.clock.advance(interval)
  await seen.clock.settle()
  expect(await ui.find({ type: 'Text', text: /Could not read the builder log/ })).toBeDefined()
  expect(await ui.find({ type: 'Markdown', text: /builder reply/ })).toBeDefined()
  await ui.unmount()
})
