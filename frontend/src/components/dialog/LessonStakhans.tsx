import { Punct } from '../../types'

export function LessonStakhans({ puncts }: { puncts: Punct[] }) {
    const done = puncts.filter(step => step.checked).length
    return <div id="lesson-stakhans" role="progressbar" aria-label="Ход занятия"
        aria-valuenow={done} aria-valuemin={0} aria-valuemax={puncts.length}>
        <div className="lesson-track">
            {puncts.map(step => <span key={step.title} title={step.title} data-done={step.checked} />)}
        </div>
        <span>{done} / {puncts.length}</span>
    </div>
}
