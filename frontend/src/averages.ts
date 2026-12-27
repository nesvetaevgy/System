import { scoreTone } from './scores'
import { GRADE } from './participation'
import { Graphs, Lesson, Pk, Student } from './types'

const format = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

export function averages(lessons: Lesson[], graphs: Graphs, students: Student[]) {
    const columns = lessons.flatMap(lesson => lesson.fields.graphs_pk).map(pk => {
        const { scores, weight = 1 } = graphs[pk]
        // Integer tenths avoid rounding each term of the weighted sum.
        return { scores, weight: Math.round(weight * 10) }
    }).filter(column => column.weight > 0)
    const result = new Map<Pk, { text: string, tone: string }>()
    for (const { pk } of students) {
        let points = 0
        let total = 0
        for (const { scores, weight } of columns) {
            const grade = scores[pk]?.score.trim()
            if (!grade || !GRADE.test(grade)) continue
            points += Number(grade) * weight
            total += weight
        }
        if (!total) {
            result.set(pk, { text: '—', tone: '' })
            continue
        }
        // Compare the exact remainder before formatting the mean to two decimal places.
        const grade = Math.floor(points / total) + Number((points % total) * 10 >= total * 6)
        result.set(pk, {
            text: format.format(points / total),
            tone: scoreTone(String(grade)),
        })
    }
    return result
}
