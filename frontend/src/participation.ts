import { Graphs, Lesson, Pk, Student } from './types'

const ABSENT = /^[НПБДО-]$/i
// Only explicit cancellation notices count. A possible transfer does not cancel a lesson.
const CANCELLED = /^(?:(?:урок|занятие)\s+)?(?:отмена(?:\s+(?:урока|занятия))?|отмен[её]н[оа]?|не состоится|карантин)(?:[.!]|\s*[:—–-].*|\s+(?:из-за|по причине|в связи с)\s+.+)?$/iu
export const GRADE = /^[1-5]$/

export function isCancelledLesson({ fields }: Lesson) {
    return /^отмена:/iu.test(fields.description?.trim() ?? '') || [fields.theme_fact, fields.description].some(text => CANCELLED.test(text?.trim() ?? ''))
}

// One decision per date, including double periods and grades in any column.
export function participation(lessons: Lesson[], graphs: Graphs, students: Student[], subject: string, now = new Date()) {
    const waiting = new Set<Pk>()
    const name = subject.trim().toLowerCase()
    const threshold = name === 'информатика' ? 1 : name === 'математика' ? 3 : 0
    if (!threshold) return waiting
    const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
    if (!lessons.some(lesson => lesson.fields.date.getTime() >= today && !isCancelledLesson(lesson))) return waiting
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
            let absent = false
            let graded = false
            for (const id of days.get(day)!) {
                const value = graphs[id].scores[pk]?.score.trim()
                if (!value) continue
                if (GRADE.test(value)) {
                    graded = true
                    break
                }
                absent ||= ABSENT.test(value)
            }
            if (graded) break
            if (absent) {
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
