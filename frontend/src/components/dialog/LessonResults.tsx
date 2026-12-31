import { Student } from '../../types'
import { computeLessonYokes, fullName, pointTone } from './lessonYokes'
export { LessonStakhans } from './LessonStakhans'

function signed(value?: number) {
    if (value === undefined) return '—'
    return value > 0 ? '+' + value : String(value)
}

function Points({ value }: { value?: number }) {
    const sign = !value ? undefined : value > 0 ? 'plus' : 'minus'
    return <span data-sign={sign}>{signed(value)}</span>
}

export function PointsTotal({ value }: { value?: number }) {
    return <span className={value === undefined ? '' : 'points-total ' + pointTone(value)}
        aria-label="Итого за занятие" aria-live="polite">{signed(value)}</span>
}

export function LessonYokes({ students, results }: {
    students: Student[]
    results: ReturnType<typeof computeLessonYokes>
}) {
    return <div className="lesson-yokes report-scroll">
        <div className="points-row"><span>Баллы</span><span>Р/У</span><span>ОТВ</span><span>Штраф</span><span>Итого</span></div>
        <div className="points-list">
            {students.map(student => {
                const row = results.totals[student.pk]
                if (!row || (results.graded.has(student.pk) && !row.penalty)) return null
                return <div key={student.pk} className="points-row">
                    <span title={fullName(student)}>{fullName(student)}</span>
                    <Points value={row['Р/У']} />
                    <Points value={row['ОТВ']} />
                    <Points value={row.penalty} />
                    <PointsTotal value={row.total} />
                </div>
            })}
        </div>
    </div>
}
