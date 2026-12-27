import { matchRows, parseWorks, suggest } from './csv'

const header = '\ufeffindex,Занятие,Дата выдачи,Статус занятия,Ученик,Статус решения,Выполнено верно,Дата сдачи,Затрачено времени,Детектор вставки'
const file = 'Журнал ЯУ, 6 «А» класс, Информатика, 26.11.2026–02.01.2027.csv'
const row = (title: string, date: string, result: string) =>
    '0,"' + title + '","с ' + date + ', 15:11",Завершено досрочно,Тестов Иван,Сдано,' + result + ',"14.12, 14:45",–,–'

test('выбирается тетрадь, а не более новая презентация, кавычки и запятые сохраняются', () => {
    const works = parseWorks([header, row('Презентация А', '30.11', '100%'),
        row('Рабочая тетрадь ""А, Б""', '30.11', '0%'), row('Презентация Б', '14.12', '100%')].join('\r\n'), file, 2027)
    expect(works).toHaveLength(1)
    expect(works[0].title).toBe('Рабочая тетрадь "А, Б"')
    expect(works[0].issued).toBe(Date.UTC(2026, 10, 30, 15, 11))
    const first = works[0].rows[0]
    expect(suggest(first, 'П/Р')).toBe('2')
    expect(suggest({ ...first, status: 'Не сдано' }, 'П/Р')).toBe('')
})

test('переход года, пустые проценты и порядок по выдаче', () => {
    const works = parseWorks([header, row('Задание', '01.01', '–'), row('Рабочая тетрадь', '30.11', ''),
        row('Практическая', '31.12', '85 %')].join('\n'), file, 2026)
    expect(works.map(w => w.rows[0].percent)).toEqual([null, 85, null])
    expect(works[0].issued).toBe(Date.UTC(2027, 0, 1, 15, 11))
    expect(works.map(w => suggest(w.rows[0], 'П/Р'))).toEqual(['', '4', ''])
})

test('совпадение по полным словам, перестановка, ё, дубли и тёзки', () => {
    const student = { pk: 1, fields: { lastname: 'Тестов', firstname: 'Фёдор', class_pk: 1, subjects_pk: [1] } }
    const item = { name: 'Федор  Тестов', percent: 0, raw: '0%', status: 'Сдано', lessonStatus: 'Завершено' }
    expect(matchRows([item], [student])[0].student?.pk).toBe(1)
    expect(matchRows([item, item], [student]).some(r => r.student)).toBe(false)
    expect(matchRows([item], [student, { ...student, pk: 2 }])[0].student).toBeUndefined()
    expect(matchRows([{ ...item, name: 'Тестов Ф' }], [student])[0].student).toBeUndefined()
})

test('пороги практической и домашней работы без округления', () => {
    const points = [0, 39, 39.99, 40, 69, 69.99, 70, 89, 89.99, 90, 99, 99.99, 100]
    const first = parseWorks([header, row('Практическая', '30.11', '100%')].join('\n'), file, 2026)[0].rows[0]
    expect(points.map(percent => suggest({ ...first, percent }, 'П/Р')).join('')).toBe('2223334445555')
    expect(points.map(percent => suggest({ ...first, percent }, 'Д/Р')).join('')).toBe('2223334444445')
    for (const lessonStatus of ['', 'Не завершено', 'Активно', 'Запланировано']) {
        expect(suggest({ ...first, lessonStatus }, 'Д/Р')).toBe('')
    }
    for (const percent of [null, -1, 101, NaN]) expect(suggest({ ...first, percent }, 'Д/Р')).toBe('')
})

test('активная работа не вытесняет завершённую, пропуск или невалидный процент не равен нулю', () => {
    const works = parseWorks([header,
        row('Задание', '01.01', '100%').replace('Завершено досрочно', 'Активно'),
        ...['0%', '–', '', '101%', '0', '"99,99%"'].map(p => row('Тетрадь', '30.11', p))
    ].join('\n'), file, 2026)
    expect(works).toHaveLength(1)
    expect(works[0].rows.map(r => suggest(r, 'Д/Р'))).toEqual(['2', '', '', '', '', '4'])
})
