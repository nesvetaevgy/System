import { memo, useState } from 'react'
import { scoreTone } from '../../scores'
import { Cell, Pk } from '../../types'
import { ScorePicker } from './ScorePicker'

export interface ScoreCellProps {
    lessonPk: Pk
    graphPk: Pk | null
    label: string
    studentPk: Pk
    studentName: string
    date?: string
    cell?: Cell
    hint?: string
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
    lessonPk, graphPk, label, studentPk, studentName, date, cell, hint, save,
}: ScoreCellProps) {
    const value = cell?.score ?? ''
    // A reply may update the saved score while a newer edit is already in progress.
    const [draft, setDraft] = useState<string>()
    const [pending, setPending] = useState<{ value: string }>()
    const baseline = pending?.value ?? value
    const [picking, setPicking] = useState(false)

    async function commit(next: string) {
        setDraft(undefined)
        if (next === baseline) return

        const request = { value: next }
        setPending(request)
        try {
            await save(lessonPk, graphPk, label, studentPk, next, !!hint)
        } catch {
            // The request layer reports errors. The last saved score stays in props.
        } finally {
            setPending(current => current === request ? undefined : current)
        }
    }

    const help = hint ? `Дневник.ру: ${hint}` : undefined

    return <div className={`table-score-wrapper${hint ? ' suggestion' : ''}`} title={hint && value ? `Было ${value} → ${hint}` : help}>
        <input
            className={`table-score ${scoreTone(value)}`.trim()}
            value={draft ?? baseline}
            onChange={event => setDraft(event.currentTarget.value)}
            autoComplete="off"
            enterKeyHint="done"
            onBlur={event => commit(event.currentTarget.value)}
            onPointerDown={event => {
                event.currentTarget.inputMode = event.pointerType === 'touch' ? 'none' : 'text'
            }}
            onClick={event => {
                if (event.currentTarget.inputMode === 'none') setPicking(true)
            }}
            aria-label={help ?? `${studentName}, ${label}`}
            onKeyDown={event => {
                if (event.key === 'Enter') event.currentTarget.blur()
                if (event.key === 'Escape') {
                    event.currentTarget.value = baseline
                    event.currentTarget.blur()
                }
            }}
        />
        {hint && <span className="score-hint" data-tone={scoreTone(hint)} aria-hidden="true">{hint}</span>}
        {picking && <ScorePicker name={studentName} label={label} date={date} score={baseline}
            close={next => {
                setPicking(false)
                if (next !== undefined) commit(next)
            }} />}
    </div>
})
