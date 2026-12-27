import { schoolYear } from './journalSelectors'
import { Graphs, Lesson } from './types'

const CONTROL_WORK_LABELS = new Set(['КР', 'КОНТРОЛЬ', 'К/Р', 'ВК/Р', 'ВКР', 'ИК/Р', 'ИКР'])

export function hasControlWork(graphs: Graphs, lesson: Lesson) {
    return lesson.fields.graphs_pk.some(pk => {
        const label = graphs[pk]?.label.trim().toUpperCase()
        return !!label && CONTROL_WORK_LABELS.has(label)
    })
}

export function nextControlDate(lessons: Lesson[], graphs: Graphs, current: Lesson) {
    const year = schoolYear(current.fields.date)
    let next: Date | undefined
    let control = false
    for (const lesson of lessons) {
        const { date, subject_pk, class_pk } = lesson.fields
        if (class_pk !== current.fields.class_pk || subject_pk !== current.fields.subject_pk
            || date <= current.fields.date || (next && date > next) || schoolYear(date) !== year) continue
        if (!next || date < next) {
            next = date
            control = false
        }
        control ||= hasControlWork(graphs, lesson)
    }
    return control ? next : undefined
}
