import { Student } from '../../types'

export const defaultTemplate = {
    recipient: 'Директору',
    school: '',
    director: '',
    teacher: '',
    signature: '',
    title: 'Докладная',
}
export type Template = typeof defaultTemplate
export function memoDraft(template: Template, students: Student[], group: string, subject: string,
    lessonDate: Date, notes: string[], today = new Date()) {
    const date = lessonDate.toLocaleDateString('ru-RU', { timeZone: 'UTC' })
    const groupName = group.trim().replace(/\s+класс$/i, '')
    return {
        ...template,
        intro: `Я, ${template.teacher}, учитель информатики и математики, вынужден сообщить о неподобающем поведении учеников ${groupName} класса.`,
        context: `${date}, предмет «${subject}».`,
        pupils: students.map(({ pk, fields }, index) => ({
            pk, name: [fields.lastname, fields.firstname].join(' '), reason: notes[index] ?? '',
        })),
        date: today.toLocaleDateString('ru-RU'),
    }
}

export function memoText(draft: ReturnType<typeof memoDraft>, reasons: string[]) {
    return [draft.intro, draft.context, ...draft.pupils.map(({ name }, i) =>
        [name, reasons[i].trim()].filter(Boolean).join(' — '))].join('\n')
}
