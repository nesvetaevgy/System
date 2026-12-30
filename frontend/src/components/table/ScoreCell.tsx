import { KeyboardEvent, memo, useRef, useState } from 'react'
import { manualGrade } from '../navigation/portraitMotion'
import { scoreTone } from '../../scores'
import { Cell, Pk } from '../../types'
import { pointLabels, pointTone } from '../dialog/lessonYokes'
import { ScorePicker } from './ScorePicker'

function moveFocus(event: KeyboardEvent<HTMLInputElement>) {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.nativeEvent.isComposing) return
    const dx = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    const dy = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0
    if (!dx && !dy) return
    const input = event.currentTarget
    const column = input.closest('.table-scores')
    const table = input.closest('#table')
    if (!table || !column) return
    const row = Array.from(column.children).indexOf(input.parentElement!)
    const columns = Array.from(table.querySelectorAll('.table-graphs:not([inert]) .table-scores'))
    const target = columns[columns.indexOf(column) + dx]?.children[row + dy]?.querySelector('input')
    event.preventDefault()
    if (!target) return
    target.focus({ preventScroll: true })
    target.select()
    target.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
}

export interface ScoreCellProps {
    lessonPk: Pk
    graphPk: Pk | null
    label: string
    studentPk: Pk
    studentName: string
    date?: string
    cell?: Cell
    hint?: string
    waiting?: boolean
    paused?: boolean
    locked?: boolean
    save: (
        lessonPk: Pk,
        graphPk: Pk | null,
        label: string,
        studentPk: Pk,
        value: string,
        suggested: boolean,
    ) => Promise<boolean>
}

export const ScoreCell = memo(function ScoreCell({
    lessonPk, graphPk, label, studentPk, studentName, date, cell, hint, save, waiting, paused, locked,
}: ScoreCellProps) {
    if (locked) hint = undefined
    const value = cell?.score ?? ''
    const tone = /^(?:[+-]\d+|0)$/.test(value) && pointLabels.some(item => item === label)
        ? pointTone(Number(value)) : scoreTone(value)
    // A reply may update the saved score while a newer edit is already in progress.
    const [draft, setDraft] = useState<string>()
    const [pending, setPending] = useState<{ value: string }>()
    const baseline = pending?.value ?? value
    const [picking, setPicking] = useState(false)
    const input = useRef<HTMLInputElement>(null)

    async function commit(next: string) {
        setDraft(undefined)
        if (locked || next === baseline) return

        const request = { value: next }
        setPending(request)
        try {
            const react = manualGrade(next, input.current)
            if (await save(lessonPk, graphPk, label, studentPk, next, !!hint)) react?.()
        } catch {
            // The request layer reports errors. The last saved score stays in props.
        } finally {
            setPending(current => current === request ? undefined : current)
        }
    }

    const help = hint ? `Дневник.ру: ${hint}` : undefined

    return <div className={`table-score-wrapper${hint ? ' suggestion' : ''}`} data-student={studentPk} data-frozen={paused || undefined} data-wait={waiting || undefined}
        title={hint && value ? `Было ${value} → ${hint}` : help}>
        <input
            ref={input}
            readOnly={locked}
            className={`table-score ${tone}`.trim()}
            value={draft ?? baseline}
            onChange={event => setDraft(event.currentTarget.value)}
            autoComplete="off"
            enterKeyHint="done"
            onBlur={event => commit(event.currentTarget.value)}
            onPointerDown={event => {
                event.currentTarget.inputMode = event.pointerType === 'touch' ? 'none' : 'text'
            }}
            onClick={event => {
                if (!locked && event.currentTarget.inputMode === 'none') setPicking(true)
            }}
            aria-label={help ?? `${studentName}, ${label}`}
            onKeyDown={event => {
                moveFocus(event)
                if (event.key === 'Enter') event.currentTarget.blur()
                if (event.key === 'Escape') {
                    event.currentTarget.value = baseline
                    event.currentTarget.blur()
                }
            }}
        />
        {hint && <span className="score-hint" data-tone={scoreTone(hint)} data-mark={hint.toUpperCase()} aria-hidden="true">{hint}</span>}
        {!locked && picking && <ScorePicker name={studentName} label={label} date={date} score={baseline}
            close={next => {
                setPicking(false)
                if (next !== undefined) commit(next)
            }} />}
    </div>
})
