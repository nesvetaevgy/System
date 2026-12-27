import { FocusEvent, memo, useState } from 'react'
import { scoreTone } from '../../scores'
import { Cell, Pk } from '../../types'

export interface ScoreCellProps {
    lessonPk: Pk
    graphPk: Pk | null
    label: string
    studentPk: Pk
    studentName: string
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
    lessonPk, graphPk, label, studentPk, studentName, cell, hint, save,
}: ScoreCellProps) {
    const value = cell?.score ?? ''
    // A reply may update the saved score while a newer edit is already in progress.
    const [draft, setDraft] = useState<string>()
    const [pending, setPending] = useState<{ value: string }>()
    const baseline = pending?.value ?? value

    async function onBlur(event: FocusEvent<HTMLInputElement>) {
        const next = event.currentTarget.value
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

    return <div className={`table-score-wrapper${hint ? ' suggestion' : ''}`} title={help}>
        <input
            className={`table-score ${scoreTone(value)}`.trim()}
            value={draft ?? baseline}
            onChange={event => setDraft(event.currentTarget.value)}
            onBlur={onBlur}
            aria-label={help ?? `${studentName}, ${label}`}
            onKeyDown={event => {
                if (event.key === 'Enter') event.currentTarget.blur()
                if (event.key === 'Escape') {
                    event.currentTarget.value = baseline
                    event.currentTarget.blur()
                }
            }}
        />
        {hint && <span className="score-hint" aria-hidden="true">{hint}</span>}
    </div>
})
