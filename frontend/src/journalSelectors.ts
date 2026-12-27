import { Pk } from './types'

export function selectStudents<T extends { fields: { class_pk: Pk, subjects_pk: Pk[] } }>(
    students: T[],
    classPk: Pk,
    subjectPk: Pk,
) {
    return students.filter(({ fields }) =>
        fields.class_pk === classPk && fields.subjects_pk.includes(subjectPk),
    )
}

export function schoolYear(date: Date) {
    return date.getUTCFullYear() - (date.getUTCMonth() < 8 ? 1 : 0)
}

export function periodFor(title: string, quarter: number) {
    return /^1[01](?!\d)/.test(title.trim()) ? `s${Math.ceil(quarter / 2)}` : `q${quarter}`
}

export function selectLessons<T extends {
    fields: { subject_pk: Pk, class_pk: Pk, quarter: number, date: Date }
}>(lessons: T[], subjectPk: Pk, classPk: Pk, period: string, year: number) {
    return lessons
        .filter(({ fields }) =>
            fields.subject_pk === subjectPk
            && fields.class_pk === classPk
            && schoolYear(fields.date) === year
            && (period === `q${fields.quarter}` || period === `s${Math.ceil(fields.quarter / 2)}`),
        )
        .sort((a, b) => a.fields.date.getTime() - b.fields.date.getTime())
}
