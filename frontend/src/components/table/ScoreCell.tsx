import { ChangeEvent, memo, useEffect, useRef } from 'react'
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
    const input = useRef<HTMLInputElement>(null)
    const value = cell?.score ?? ''

    useEffect(() => {
        if (input.current) input.current.value = value
    }, [value])

    async function onBlur(event: ChangeEvent<HTMLInputElement>) {
        const field = event.currentTarget
        if (field.value === value) return
        const next = field.value
        try {
            const applied = await save(lessonPk, graphPk, label, studentPk, next, !!hint)
            if (!applied && field.value === next) field.value = value
        } catch {
            field.value = value
        }
    }

    const help = hint ? `Дневник.ру: ${hint}` : undefined

    return <div className={`table-score-wrapper${hint ? ' suggestion' : ''}`} title={help}>
        <input
            ref={input}
            className={`table-score ${scoreTone(value)}`.trim()}
            defaultValue={value}
            onBlur={onBlur}
            aria-label={help ?? `${studentName}, ${label}`}
            onKeyDown={event => {
                if (event.key === 'Enter') event.currentTarget.blur()
                if (event.key === 'Escape') {
                    event.currentTarget.value = value
                    event.currentTarget.blur()
                }
            }}
        />
        {hint && <span className="score-hint" aria-hidden="true">{hint}</span>}
    </div>
})
