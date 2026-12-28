import { selectStudents } from './journalSelectors'
import { Student } from './types'

test('one student belongs to specific class and subject pairs only', () => {
    const students = [{ pk: 3, fields: { class_pk: 1, subjects_pk: [2], enrollments: [[4, 5]] } }] as Student[]
    expect(selectStudents(students, 1, 2)).toEqual(students)
    expect(selectStudents(students, 4, 5)).toEqual(students)
    expect(selectStudents(students, 4, 2)).toEqual([])
})
