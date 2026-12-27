import { createLesson } from './lessons'
import { loadJournal } from './useJournal'
import { fetchGet, fetchPost } from './utils'

jest.mock('./utils', () => ({ fetchGet: jest.fn(), fetchPost: jest.fn() }))

const lesson = { pk: 7, fields: { date: '2026-09-01', theme: 'Тема' } }

test('загрузка преобразует дату без изменения ответа API', async () => {
    jest.mocked(fetchGet).mockResolvedValue({ allLessons: [lesson] })
    const { allLessons: [parsed] } = await loadJournal()
    expect(fetchGet).toHaveBeenCalledWith('get_journal')
    expect(parsed.fields.date).toEqual(new Date('2026-09-01'))
    expect(parsed.fields.theme).toBe('Тема')
    expect(lesson.fields.date).toBe('2026-09-01')
})

test('копирование передаёт исходный урок и возвращает дату', async () => {
    jest.mocked(fetchPost).mockResolvedValue(lesson)
    const params = { subject_pk: 1, class_pk: 2, quarter: 3, copy_lesson_pk: 4 }
    const copy = await createLesson(params)
    expect(fetchPost).toHaveBeenCalledWith('create_lesson', params)
    expect(copy.fields.date).toEqual(new Date('2026-09-01'))
})
