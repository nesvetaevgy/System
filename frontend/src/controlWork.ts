import { Graphs, Lesson, Pk } from './types'

const CONTROL_WORK_LABELS = new Set(['КР', 'КОНТРОЛЬ', 'К/Р', 'ВК/Р', 'ВКР', 'ИК/Р', 'ИКР'])

export function isControlLabel(label?: string) {
    return !!label && CONTROL_WORK_LABELS.has(label.trim().toUpperCase())
}

export function hasControlWork(graphs: Graphs, lesson: { fields: Pick<Lesson['fields'], 'graphs_pk'> }) {
    return lesson.fields.graphs_pk.some(pk => isControlLabel(graphs[pk]?.label))
}

// Input is sorted by date for one class, subject and school year, across periods.
export function controlWarnings(lessons: Lesson[], graphs: Graphs) {
    const warnings = new Map<Pk, Date>()
    let previous: Lesson[] = []
    let current: Lesson[] = []
    for (const lesson of lessons) {
        const date = lesson.fields.date
        if (date.getTime() !== current[0]?.fields.date.getTime()) {
            previous = current
            current = []
        }
        current.push(lesson)
        if (previous.length && hasControlWork(graphs, lesson)) {
            for (const { pk } of previous) warnings.set(pk, date)
            previous = []
        }
    }
    return warnings
}
