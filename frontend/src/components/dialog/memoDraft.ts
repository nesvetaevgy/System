import { Student } from '../../types'

export const defaultTemplate = {
    recipient: 'Директору',
    school: process.env.REACT_APP_MEMO_SCHOOL || '________________',
    director: process.env.REACT_APP_MEMO_DIRECTOR || '________________',
    teacher: process.env.REACT_APP_MEMO_TEACHER || '________________',
    signature: process.env.REACT_APP_MEMO_SIGNATURE || '________________',
    title: 'Докладная',
}
export type Template = typeof defaultTemplate
export function studentReference({ fields }: Student) {
    const { lastname: last, firstname: first, patronymic: middle = '' } = fields
    const neutral = 'ФИО: ' + [last, first].filter(Boolean).join(' ')
    if (![last, first, ...(middle ? [middle] : [])].every(part => /^[А-ЯЁ][а-яё]+$/.test(part))) return neutral
    if ((!middle || /ич$/.test(middle)) && /(ов|ев|ёв|ин|ын|ский|цкий)$/.test(last)) {
        const surname = last.endsWith('ий') ? last.slice(0, -2) + 'ого' : last + 'а'
        const exceptions: Record<string, string> = { Павел: 'Павла', Лев: 'Льва', Пётр: 'Петра', Петр: 'Петра', Илья: 'Ильи' }
        const name = exceptions[first] ?? (/[йь]$/.test(first) ? first.slice(0, -1) + 'я'
            : /[бвгджзклмнпрстфхцчшщ]$/.test(first) ? first + 'а' : '')
        if (name) return 'ученика ' + [surname, name].join(' ')
    }
    if ((!middle || /(овна|евна|ична)$/.test(middle)) && /(ова|ева|ёва|ина|ына|ская|цкая)$/.test(last)
        && /[ая]$/.test(first)) {
        const surname = last.replace(/ая$/, 'ой').replace(/а$/, 'ой')
        const name = first.slice(0, -1) + (/(я|[гкхжчшщ]а)$/.test(first) ? 'и' : 'ы')
        return 'ученицы ' + [surname, name].join(' ')
    }
    return neutral
}

export function memoDraft(template: Template, students: Student[], group: string, subject: string,
    lessonDate: Date, notes: string[], today = new Date()) {
    const references = students.map(studentReference)
    const declined = references.filter(name => !name.startsWith('ФИО:'))
    const neutral = references.filter(name => name.startsWith('ФИО:'))
    const last = declined.pop()
    const people = last ? 'Наблюдения касаются ' +
        (declined.length ? declined.join(', ') + ' и ' : '') + last + '.' : ''
    const date = lessonDate.toLocaleDateString('ru-RU', { timeZone: 'UTC' })
    return {
        ...template,
        intro: 'Я, учитель информатики и математики ' + template.teacher + ', вынужден сообщить о следующем.',
        body: [date + ', ' + group + ' класс, предмет «' + subject + '».', people,
            ...neutral.map(name => name + '.')].filter(Boolean).join(' '),
        reason: notes.join('\n'),
        date: today.toLocaleDateString('ru-RU'),
    }
}
