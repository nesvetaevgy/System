import { useState } from 'react'
import { periodFor } from '../../journalSelectors'
import { checkSession, csrfToken } from '../../session'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { Window98 } from '../dialog/Window98'
import './Reports.css'

interface Selection {
    selectedSubjectPk: number
    year: number
    period: string
}

interface Preview {
    title: string
    rows: (string | number)[][]
    notes: string[]
    version: string
}

const headers = ['Класс', 'Период', 'Учеников', 'Отл', 'Хор', 'Уд', 'Неуд', 'Н/А', 'ОСВ', 'ЗЧ', 'НЗ',
    'Нет оценки', 'Средний балл', '% успев.', '% кач. зн.', 'Общий СОУ (%)']

export default function Reports(props: Selection) {
    const [anchor, setAnchor] = useState<HTMLButtonElement>()
    const [open, setOpen] = useState(false)
    return <>
        <button className="button backup-trigger" aria-haspopup="dialog"
            onClick={event => setAnchor(event.currentTarget)}>Отчёты</button>
        {anchor && <Window98 title="Отчёты" anchor={anchor} cancel={() => setAnchor(undefined)}>
            <div className="catalog-form report-menu">
                <button disabled>КТП</button>
                <button disabled>Анализ контрольных работ</button>
                <button data-initial onClick={() => { setAnchor(undefined); setOpen(true) }}>Успеваемость</button>
                <button disabled>Выполнение программ</button>
            </div>
        </Window98>}
        {open && <Performance {...props} close={() => setOpen(false)} />}
    </>
}

function Performance(props: Selection & { close: () => void }) {
    const { allClasses, allSubjects } = useJournal()
    const [subject, setSubject] = useState(props.selectedSubjectPk)
    const [period, setPeriod] = useState(props.period)
    const [group, setGroup] = useState(0)
    const [preview, setPreview] = useState<Preview>()
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const course = allSubjects.find(item => item.pk === subject)
    const groups = allClasses.filter(item => course?.fields.classes_pk.includes(item.pk))
    const available = groups.filter(item => periodFor(item.fields.title, 1)[0] === period[0])
    const year = props.year

    function reset() {
        setPreview(undefined)
        setError('')
        setGroup(0)
    }

    async function request(version?: string) {
        setBusy(true)
        setError('')
        try {
            await finishEdits()
            const body = new URLSearchParams({ year: String(year), subject: String(subject), period, group: String(group) })
            if (version) body.set('version', version)
            const response = await fetch('/interface/performance', {
                method: 'POST', headers: { 'X-CSRFToken': csrfToken() }, body,
            })
            checkSession(response.status)
            if (!response.ok) {
                const data = await response.json().catch(() => ({}))
                throw new Error(data.error || 'Не удалось получить отчёт.')
            }
            if (!version) {
                setPreview(await response.json())
                return
            }
            const link = document.createElement('a')
            link.href = URL.createObjectURL(await response.blob())
            link.download = `Успеваемость — ${course?.fields.title} — ${year} — ${period}.ods`
            link.click()
            setTimeout(() => URL.revokeObjectURL(link.href), 60000)
        } catch (reason) {
            setPreview(undefined)
            setError(reason instanceof Error ? reason.message : 'Не удалось получить отчёт.')
        } finally { setBusy(false) }
    }

    return <Window98 title={`Успеваемость · ${year}/${year + 1}`} cancel={() => !busy && props.close()}>
        <div className="catalog-form performance">
            <div className="report-filters">
                <label>Предмет<select disabled={busy} value={subject}
                    onChange={event => { reset(); setSubject(Number(event.target.value)) }}>
                    {allSubjects.map(s => <option key={s.pk} value={s.pk}>{s.fields.title}</option>)}
                </select></label>
                <label>Период<select disabled={busy} value={period}
                    onChange={event => { reset(); setPeriod(event.target.value) }}>
                    {['q1', 'q2', 'q3', 'q4', 's1', 's2'].map(p =>
                        <option key={p} value={p}>{p[1]} {p[0] === 's' ? 'семестр' : 'четверть'}</option>)}
                </select></label>
                <label>Класс<select disabled={busy} value={group}
                    onChange={event => { reset(); setGroup(Number(event.target.value)) }}>
                    <option value="0">Все классы</option>
                    {available.map(g => <option key={g.pk} value={g.pk}>{g.fields.title}</option>)}
                </select></label>
            </div>
            <div>{period[0] === 's' ? 'Семестры для 10–11 классов.' : 'Для 10–11 классов выберите семестр.'}
                {' '}Берём средневзвешенный балл без округления. Например, 4,59 даёт 4, а 4,60 даёт 5.</div>
            {!available.length && <div role="alert">Нет классов для выбранного периода.</div>}
            {error && <div role="alert">{error}</div>}
            {preview && <>
                <div>{preview.title}</div>
                <div className="report-grid" tabIndex={0}>
                    <table><thead><tr>{headers.map(h => <th key={h}>{h}</th>)}</tr></thead>
                        <tbody>{preview.rows.map((row, i) => <tr key={i}>
                            {row.map((v, j) => <td key={j} className={j === 11 && v ? 'missing' : ''}>
                                {typeof v === 'number' ? v.toLocaleString('ru-RU') : v}
                            </td>)}
                        </tr>)}</tbody>
                    </table>
                </div>
                {!!preview.notes.length && <div role="status">Проверьте состав и итоги
                    {preview.notes.map((note, i) => <div key={i}>{note}</div>)}
                </div>}
            </>}
            <footer>
                <button disabled={!available.length || busy} onClick={() => request()}>Предпросмотр</button>
                <button disabled={!preview || busy} onClick={() => request(preview?.version)}>Скачать ODS</button>
            </footer>
        </div>
    </Window98>
}
