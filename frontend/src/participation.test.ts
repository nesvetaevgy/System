import { participation } from './participation'
import { averages } from './averages'
import { Graphs, Lesson, Student } from './types'

const now = new Date(2026, 8, 4)
const students = [{ pk: 1 }] as Student[]
function sample(values: string[], dates?: number[]) {
    const graphs: Graphs = {}
    const lessons = values.map((score, i) => {
        graphs[i] = { label: 'Д/Р', note: '', files_pk: [], scores: { 1: { score, note: '' } } }
        const date = new Date(Date.UTC(2026, 8, dates?.[i] ?? i + 1))
        return { fields: { date, graphs_pk: [i] } } as Lesson
    })
    return { graphs, lessons }
}

function waiting(values: string[], dates?: number[], subject = 'Информатика') {
    const { graphs, lessons } = sample([...values, ''], [...(dates ?? values.map((_, i) => i + 1)), 8])
    return participation(lessons, graphs, students, subject, now).has(1)
}

test('подсветка зависит от оставшихся занятий в текущем периоде', () => {
    const { graphs, lessons } = sample(['', '', ''], [1, 4, 5])
    const check = () => participation(lessons, graphs, students, 'Информатика', now).has(1)
    expect(check()).toBe(true)
    lessons[1].fields.theme_fact = 'Карантин'
    lessons[2].fields.transfer_reason = 'Карантин'
    expect(check()).toBe(true)
    lessons[2].fields.description = 'Урок отменён'
    expect(check()).toBe(false)
    lessons[2].fields.description = 'Занятие отменено из-за карантина'
    expect(check()).toBe(false)
    lessons[2].fields.description = 'Обсуждаем карантин'
    expect(check()).toBe(true)
    lessons.pop()
    lessons[1].fields.theme_fact = ''
    expect(check()).toBe(true)
    lessons.pop()
    expect(check()).toBe(false)
})

test('один завершённый день без оценки включает подсветку до любой оценки', () => {
    expect(waiting([''])).toBe(true)
    expect(waiting(['', '', ''])).toBe(true)
    expect(waiting(['', '', '4'])).toBe(false)
    expect(waiting(['', '5', ''])).toBe(true)
    expect(waiting(['', '1', ''], [1, 2, 2])).toBe(false)
    expect(waiting(['', ''], [4, 5])).toBe(false)
    expect(waiting(['', '5'], [1, 5])).toBe(true)
    expect(waiting(['', '2'], [1, 4])).toBe(false)
})

test('пропуски не считаются днями без оценки и не заменяют оценку', () => {
    expect(waiting(['Н', 'П', 'Б'])).toBe(false)
    expect(waiting(['', 'н', 'Д'])).toBe(true)
    expect(waiting(['', 'О'], [1, 4])).toBe(false)
    expect(waiting(['5', '-'])).toBe(false)
})

test('вес графы учитывается, нули и отметки исключаются', () => {
    const { graphs, lessons } = sample(['5', '3', 'Н', '2', '', '+'])
    const mean = () => averages(lessons, graphs, students).get(1)?.text
    graphs[0].weight = 2
    graphs[3].weight = 0
    expect(mean()).toBe('4,33')
    graphs[0].weight = 0.5
    expect(mean()).toBe('3,67')
    graphs[1].weight = 0
    expect(mean()).toBe('5,00')
    graphs[0].weight = 0
    expect(mean()).toBe('—')
    expect(averages([], graphs, students).get(1)?.text).toBe('—')
})

test('математика требует трёх дат, другие предметы не подсвечиваются', () => {
    expect(waiting(['', '', ''], [1, 1, 2], 'Математика')).toBe(false)
    expect(waiting(['', '', ''], [1, 2, 3], 'Математика')).toBe(true)
    expect(waiting(['', 'Н', ''], [1, 2, 3], 'Математика')).toBe(false)
    expect(waiting(['', '', '', '5'], [1, 2, 3, 4], 'Математика')).toBe(false)
    expect(waiting(['', '', ''], [1, 2, 3], 'Дизайн')).toBe(false)
})

test('цвет среднего меняется начиная с шести десятых', () => {
    const { graphs, lessons } = sample(['4', '5'])
    const mean = () => averages(lessons, graphs, students).get(1)
    expect(mean()).toEqual({ text: '4,50', tone: 'green' })
    graphs[0].weight = 3
    graphs[1].weight = 2
    expect(mean()).toEqual({ text: '4,40', tone: 'green' })
    graphs[0].weight = 2
    graphs[1].weight = 3
    expect(mean()).toEqual({ text: '4,60', tone: 'blue' })
    graphs[0].scores[1].score = '2'
    graphs[1].scores[1].score = '3'
    expect(mean()?.tone).toBe('yellow')
    graphs[0].weight = 4
    expect(mean()?.tone).toBe('red')
})

test('цвет определяется до округления среднего для отображения', () => {
    const { graphs, lessons } = sample(['4', '5', 'Н'])
    const result = () => averages(lessons, graphs, students).get(1)
    graphs[0].weight = 4.1
    graphs[1].weight = 5.9
    expect(result()).toEqual({ text: '4,59', tone: 'green' })
    graphs[1].weight = 6.1
    // 4,598… — на экране 4,60, но цвет ещё зелёный.
    expect(result()).toEqual({ text: '4,60', tone: 'green' })
    graphs[0].weight = 0.2
    graphs[1].weight = 0.3
    expect(result()).toEqual({ text: '4,60', tone: 'blue' })
    graphs[0].weight = 0
    graphs[1].weight = 0
    expect(result()).toEqual({ text: '—', tone: '' })
})

test('оценка с нулевым весом в день пропуска снимает подсветку, но не влияет на среднее', () => {
    const { graphs, lessons } = sample(['', 'Н', '5'], [1, 2, 2])
    graphs[2].weight = 0
    expect(participation(lessons, graphs, students, 'Информатика', now).has(1)).toBe(false)
    expect(averages(lessons, graphs, students).get(1)?.text).toBe('—')
})
