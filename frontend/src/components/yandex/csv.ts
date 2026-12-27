import { Student } from '../../types'

export interface ResultRow { name: string, raw: string, percent: number | null, status: string, lessonStatus: string }
export interface Work { title: string, issued: number, rows: ResultRow[] }
export type Label = 'Д/Р' | 'П/Р'

const clean = (s: string) => s.normalize('NFKC').replace(/[\u200b\ufeff]/g, '').trim().replace(/\s+/g, ' ')
const normalize = (s: string) => clean(s).toLowerCase().replace(/ё/g, 'е')
const invalid = 'Проверьте заголовки, кавычки и число полей в CSV.'

// RFC 4180: quoted commas, escaped quotes and newlines within a field.
function* records(source: string) {
    let row: string[] = [], field = '', quoted = false, closed = false
    const text = source.replace(/^\ufeff/, '') + '\n'
    for (let i = 0; i < text.length; i++) {
        const char = text[i]
        if (quoted) {
            if (char !== '"') field += char
            else if (text[i + 1] === '"') { field += '"'; i++ }
            else { quoted = false; closed = true }
        } else if (char === ',' || char === '\n' || char === '\r') {
            row.push(clean(field))
            field = ''
            closed = false
            if (char !== ',') {
                if (row.some(Boolean)) yield row
                row = []
            }
        } else if (closed) {
            if (!/\s/.test(char)) throw Error(invalid)
        } else if (char === '"') {
            if (field.trim()) throw Error(invalid)
            quoted = true
        } else field += char
    }
    if (quoted) throw Error(invalid)
}

function dateKey(day: number, month: number, year: number) {
    const date = new Date(Date.UTC(year, month - 1, day))
    return date.getUTCMonth() === month - 1 && date.getUTCDate() === day ? date.getTime() : NaN
}

function issueTime(value: string, range: number[], schoolYear: number) {
    const match = value.match(/^(?:[сc]\s*)?(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?(?:\s*,?\s*(\d{1,2}):(\d{2}))?$/i)
    if (!match) return NaN
    const [, d, m, y, h = '0', min = '0'] = match
    if (+h > 23 || +min > 59) return NaN
    const years = y ? [+y] : range.length ? Array.from(new Set(range.map(t => new Date(t).getUTCFullYear())))
        : [schoolYear + (+m < 9 ? 1 : 0)]
    const dates = years.map(year => dateKey(+d, +m, year))
        .filter(t => !range.length || (t >= range[0] && t <= range[1]))
    return dates.length === 1 ? dates[0] + (+h * 60 + +min) * 60000 : NaN
}

export function parseWorks(source: string, filename: string, year: number) {
    const range = Array.from(filename.matchAll(/(\d{2})\.(\d{2})\.(\d{4})/g),
        match => dateKey(+match[1], +match[2], +match[3]))
    const groups = new Map<string, Work>()
    const rows = records(source)
    const headers: string[] = rows.next().value ?? []
    const indices = ['Занятие', 'Дата выдачи', 'Ученик', 'Статус решения', 'Выполнено верно', 'Статус занятия'].map(key => {
        const index = headers.indexOf(key)
        if (index === -1 || headers.lastIndexOf(key) !== index) throw Error(invalid)
        return index
    })
    for (const row of Array.from(rows)) {
        if (row.length !== headers.length) throw Error(invalid)
        const [title, date, name, status, raw, lessonStatus] = indices.map(index => row[index])
        if (!title || /презентаци/i.test(title)) continue
        const issued = issueTime(date, range.length === 2 ? range : [], year)
        if (!Number.isFinite(issued)) throw Error('Не удалось однозначно определить дату выдачи. Проверьте диапазон в имени файла.')
        const key = issued + ':' + normalize(title)
        const work = groups.get(key) ?? { title, issued, rows: [] as ResultRow[] }
        const value = raw.replace(/\s/g, '').replace(',', '.')
        const number = /^(?:\d{1,2}(?:\.\d{1,12})?|100(?:\.0{1,12})?)%$/.test(value) ? Number(value.slice(0, -1)) : NaN
        work.rows.push({ name, status, lessonStatus, raw, percent: Number.isFinite(number) ? number : null })
        groups.set(key, work)
    }
    if (!groups.size) throw Error('В файле нет подходящих работ. Презентации исключены.')
    const completed = Array.from(groups.values()).filter(work => work.rows.every(row => finished(row.lessonStatus)))
    if (!completed.length) throw Error('Нет завершённых работ с однозначным статусом занятия.')
    return completed.sort((a, b) => b.issued - a.issued || a.title.localeCompare(b.title))
}

function finished(status: string) {
    return /^завершено(?: досрочно| автоматически)?$/.test(normalize(status))
}

export function suggest(row: ResultRow, label: Label) {
    const p = row.percent
    if (!finished(row.lessonStatus) || normalize(row.status) !== 'сдано'
        || p === null || !Number.isFinite(p) || p < 0 || p > 100) return ''
    return p < 40 ? '2' : p < 70 ? '3' : p < (label === 'Д/Р' ? 100 : 90) ? '4' : '5'
}

const nameKey = (s: string) => normalize(s).split(' ').sort().join(' ')
export function matchRows(rows: ResultRow[], students: Student[]) {
    const candidates = rows.map(row => {
        const key = nameKey(row.name)
        return students.filter(({ fields: f }) => {
            const short = f.lastname + ' ' + f.firstname
            return !!f.lastname && !!f.firstname && (nameKey(short) === key ||
                (!!f.patronymic && nameKey(short + ' ' + f.patronymic) === key))
        })
    })
    const counts = new Map<number, number>()
    candidates.forEach(list => list.forEach(({ pk }) => counts.set(pk, (counts.get(pk) ?? 0) + 1)))
    return rows.map((row, i) => {
        const list = candidates[i]
        const student = list.length === 1 && counts.get(list[0].pk) === 1 ? list[0] : undefined
        const conflict = !list.length ? 'Нет совпадения' : list.length > 1 ? 'Несколько совпадений' : 'Повтор в CSV'
        return { ...row, student, candidates: list, conflict: student ? '' : conflict }
    })
}
