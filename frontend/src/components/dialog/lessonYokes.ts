import { Graphs, Lesson, Pk, Student } from '../../types'

export const pointLabels = ['Р/У', 'ОТВ'] as const
export type Points = { 'Р/У'?: number, 'ОТВ'?: number, penalty?: number, total: number }
export function pointTone(value: number) {
    return value <= -2 ? 'red' : value === -1 ? 'yellow' : value < 2 ? 'green' : 'blue'
}
export const fullName = ({ fields }: Student) => `${fields.lastname} ${fields.firstname}`.trim()

export function computeLessonYokes(graphs: Graphs, students: Student[], lesson: Lesson) {
    const totals: Partial<Record<Pk, Points>> = {}
    const graded = new Set<Pk>()

    function add(pk: Pk, label: typeof pointLabels[number] | 'penalty', value?: string) {
        if (!value || !/^[+-]?\d+$/.test(value)) return
        const row: Points = totals[pk] ??= { total: 0 }
        row[label] = (row[label] ?? 0) + Number(value)
        row.total += Number(value)
    }

    for (const pk of lesson.fields.graphs_pk) {
        const graph = graphs[pk]
        const label = pointLabels.find(item => item === graph?.label)
        if (!label) continue
        for (const [id, cell] of Object.entries(graph.scores)) {
            if (/^[1-5]$/.test(cell.score)) graded.add(Number(id))
            else if (/^[+-]|^0$/.test(cell.score)) add(Number(id), label, cell.score)
        }
    }

    for (const task of lesson.fields.tasks) {
        const recipients = new Set<Pk>()
        for (const name of (task.student_fullname || '').split(',').map(s => s.trim()).filter(Boolean)) {
            const id = task.recipient_ids?.[name]
            if (id) {
                if (students.some(row => row.pk === id)) recipients.add(id)
                continue
            }
            const matches = students.filter(student => fullName(student).includes(name))
            const exact = matches.filter(item => fullName(item) === name)
            const student = exact.length === 1 ? exact[0] : matches.length === 1 ? matches[0] : null
            if (student) recipients.add(student.pk)
        }
        recipients.forEach(pk => {
            for (const label of pointLabels) add(pk, label, task.yokes?.[label])
        })
    }
    for (const entry of lesson.fields.penalties ?? []) {
        if (!entry.cancelled) add(entry.student_id, 'penalty', '-1')
    }
    return { totals, graded }
}
