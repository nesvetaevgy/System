import { Punct } from '../../types'

export function LessonStakhans({ puncts }: { puncts: Punct[] }) {
    const done = puncts.filter(step => step.checked).length
    return <div id="lesson-stakhans" role="progressbar" aria-label="Ход занятия"
        aria-valuenow={done} aria-valuemin={0} aria-valuemax={puncts.length}>
        <div className="lesson-track" aria-hidden="true">
            <span style={{ width: `${100 * done / Math.max(1, puncts.length)}%` }} />
        </div>
        <span>{done} / {puncts.length}</span>
    </div>
}
