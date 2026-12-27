import { controlWarnings } from './controlWork'
import { selectYearLessons } from './journalSelectors'
import { Graphs, Lesson } from './types'

const graphs: Graphs = { 1: { label: ' ик/р ', scores: {}, files_pk: [], note: '' } }

function lesson(pk: number, date: string, fields: Partial<Lesson['fields']> = {}) {
    return { pk, fields: {
        date: new Date(date), class_pk: 2, subject_pk: 3, quarter: 1, graphs_pk: [], ...fields,
    } } as Lesson
}

test('обе даты сдвоенных занятий учитываются даже на границе четвертей', () => {
    const all = [
        lesson(1, '2026-11-02', { quarter: 2 }),
        lesson(2, '2026-10-25'),
        lesson(3, '2026-10-24'),
        lesson(4, '2026-10-25'),
        lesson(5, '2026-11-02', { graphs_pk: [1], quarter: 2 }),
        lesson(6, '2026-10-26', { class_pk: 3 }),
        lesson(7, '2026-10-26', { subject_pk: 2 }),
        lesson(8, '2027-09-01', { graphs_pk: [1] }),
    ]
    const year = selectYearLessons(all, 3, 2, 2026)
    expect(year.map(({ pk }) => pk)).toEqual([3, 2, 4, 1, 5])
    const date = new Date('2026-11-02')
    expect(controlWarnings(year, graphs)).toEqual(new Map([[2, date], [4, date]]))
    expect(controlWarnings(year, {})).toEqual(new Map())
    expect(controlWarnings([], graphs)).toEqual(new Map())
})

test('несколько контрольных подряд предупреждают только на предыдущей дате', () => {
    const lessons = [
        lesson(1, '2026-10-01'), lesson(2, '2026-10-02', { graphs_pk: [1] }),
        lesson(3, '2026-10-02', { graphs_pk: [1] }), lesson(4, '2026-10-03', { graphs_pk: [1] }),
    ]
    const warnings = controlWarnings(lessons, graphs)
    expect(warnings).toEqual(new Map([
        [1, new Date('2026-10-02')], [2, new Date('2026-10-03')], [3, new Date('2026-10-03')],
    ]))
})
