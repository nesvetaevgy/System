import { Lesson, Pk } from './types'
import { fetchPost } from './utils'

export type ApiLesson = Omit<Lesson, 'fields'> & {
    fields: Omit<Lesson['fields'], 'date'> & { date: string }
}

export function parseLesson(lesson: ApiLesson): Lesson {
    return {
        ...lesson,
        fields: { ...lesson.fields, date: new Date(lesson.fields.date) }
    }
}

export async function createLesson(params: {
    subject_pk: Pk
    class_pk: Pk
    quarter: number
    copy_lesson_pk?: Pk
}) {
    return parseLesson(await fetchPost<ApiLesson>('create_lesson', params))
}
