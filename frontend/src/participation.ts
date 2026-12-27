import { Graphs, Lesson, Pk, Student } from './types'

const ABSENT = /^[НПБДО-]$/i
export const GRADE = /^[1-5]$/

// One decision per date, including double periods and grades in any column.
export function participation(lessons: Lesson[], graphs: Graphs, students: Student[], subject: string, now = new Date()) {
    const waiting = new Set<Pk>()
    const name = subject.trim().toLowerCase()
    const threshold = name === 'информатика' ? 1 : name === 'математика' ? 3 : 0
    if (!threshold) return waiting
    const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
    const days = new Map<number, Pk[]>()
    for (const { fields } of lessons) {
        const date = fields.date.getTime()
        if (date > today) continue
        if (!days.has(date)) days.set(date, [])
        days.get(date)!.push(...fields.graphs_pk)
    }

    const dates = Array.from(days.keys()).sort((a, b) => b - a)
    for (const { pk } of students) {
        let count = 0
        for (const day of dates) {
            const values = days.get(day)!.map(id => graphs[id].scores[pk]?.score.trim() ?? '')
            if (values.some(value => GRADE.test(value))) break
            if (values.some(value => ABSENT.test(value))) {
                if (day === today) break
                continue
            }
            if (day === today) continue
            count++
            if (count < threshold) continue
            waiting.add(pk)
            break
        }
    }
    return waiting
}
