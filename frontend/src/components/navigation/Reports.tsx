import { useState } from 'react'
import { periodFor } from '../../journalSelectors'
import { checkSession, csrfToken } from '../../session'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { Window98 } from '../dialog/Window98'
import './Reports.css'
import Ktp from './Ktp'

interface Selection {
    selectedClassPk: number
    selectedSubjectPk: number
    year: number
    selectedQuarter: number
    period: string
}

interface Preview {
    title: string
    rows: (string | number)[][]
    notes: string[]
    version: string
}

const analysisHeaders = ['Класс', 'В списке', 'Писали', '5', '4', '3', '2 и Ф. И.', 'Успеваемость',
    'Качество обучения', 'Проблемные темы', 'Самый низкий результат', 'Работа']
const quarters = ['q1', 'q2', 'q3', 'q4']
const programHeaders = ['№', 'Класс', 'Часов по плану', 'Дано', '% выполнения', 'Практическая часть']
const headers = ['Класс', 'Период', 'Учеников', 'Отл', 'Хор', 'Уд', 'Неуд', 'Н/А', 'ОСВ', 'ЗЧ', 'НЗ',
    'Нет оценки', 'Средний балл', '% успев.', '% кач. зн.', 'Общий СОУ (%)']

export default function Reports(props: Selection) {
    const [anchor, setAnchor] = useState<HTMLButtonElement>()
    const [open, setOpen] = useState<'programs' | 'performance' | 'analysis' | 'ktp'>()
    return <>
        <button className="button backup-trigger file-action" aria-haspopup="dialog"
            onClick={event => setAnchor(event.currentTarget)}>
            <svg viewBox="0 0 12 12" aria-hidden="true" shapeRendering="crispEdges">
                <path fill="currentColor" fillRule="evenodd" d="M1 0h7l3 3v9H1zM2 1v10h8V4H7V1zM3 2h3v1H3zM3 5h6v5H3zM4 6v1h1V6zM6 6v1h2V6zM4 8v1h1V8zM6 8v1h2V8z" />
            </svg>
            Отчеты
        </button>
        {anchor && <Window98 title="Отчеты" anchor={anchor} cancel={() => setAnchor(undefined)}>
            <div className="catalog-form report-menu">
                <button data-initial onClick={() => { setAnchor(undefined); setOpen('performance') }}>Успеваемость</button>
                <button onClick={() => { setAnchor(undefined); setOpen('programs') }}>Выполнение программ</button>
                <button onClick={() => { setAnchor(undefined); setOpen('analysis') }}>Анализ контрольных работ</button>
                <button onClick={() => { setAnchor(undefined); setOpen('ktp') }}>КТП</button>
            </div>
        </Window98>}
        {open === 'ktp' ? <Ktp {...props} close={() => setOpen(undefined)} />
            : open && <Report {...props} kind={open} close={() => setOpen(undefined)} />}
    </>
}

function Report(props: Selection & { kind: string, close: () => void }) {
    const programs = props.kind === 'programs'
    const analysis = props.kind === 'analysis'
    const quarterly = programs || analysis
    const name = analysis ? 'Анализ контрольных работ' : programs ? 'Выполнение программ' : 'Успеваемость'
    const format = quarterly ? 'XLSX' : 'DOCX'
    const { allClasses, allSubjects } = useJournal()
    const [subject, setSubject] = useState(props.selectedSubjectPk)
    const [period, setPeriod] = useState(quarterly ? `q${props.selectedQuarter}` : props.period)
    const [group, setGroup] = useState(analysis ? props.selectedClassPk : 0)
    const [preview, setPreview] = useState<Preview>()
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const course = allSubjects.find(item => item.pk === subject)
    const groups = allClasses.filter(item => course?.fields.classes_pk.includes(item.pk))
    const available = quarterly ? groups : groups.filter(item => periodFor(item.fields.title, 1)[0] === period[0])
    const year = props.year

    function reset() {
        setPreview(undefined)
        setError('')
        setGroup(0)
    }

    async function request(version?: string, output = format) {
        setBusy(true)
        setError('')
        try {
            await finishEdits()
            const body = new URLSearchParams({ year: String(year), subject: String(subject), period, group: String(group) })
            if (version) {
                body.set('version', version)
                body.set('format', output.toLowerCase())
            }
            const response = await fetch(`/interface/${props.kind}`, {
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
            link.download = `${name} — ${course?.fields.title} — ${year} — ${period}.${output.toLowerCase()}`
            link.click()
            setTimeout(() => URL.revokeObjectURL(link.href), 60000)
        } catch (reason) {
            setPreview(undefined)
            setError(reason instanceof Error ? reason.message : 'Не удалось получить отчёт.')
        } finally { setBusy(false) }
    }

    return <Window98 title={`${name} · ${year}/${year + 1}`} cancel={() => !busy && props.close()}>
        <div className="catalog-form performance">
            <div className="report-scroll" tabIndex={0} role="region" aria-label="Содержимое отчёта">
                <div className="report-body">
                    <div className="report-filters">
                        <label>Предмет<select disabled={busy} value={subject}
                            onChange={event => { reset(); setSubject(Number(event.target.value)) }}>
                            {allSubjects.map(s => <option key={s.pk} value={s.pk}>{s.fields.title}</option>)}
                        </select></label>
                        <label>Период<select disabled={busy} value={period}
                            onChange={event => { reset(); setPeriod(event.target.value) }}>
                            {(quarterly ? quarters : [...quarters, 's1', 's2']).map(p =>
                                <option key={p} value={p}>{p[1]} {p[0] === 's' ? 'семестр' : 'четверть'}</option>)}
                        </select></label>
                        <label>Класс<select disabled={busy} value={group}
                            onChange={event => { reset(); setGroup(Number(event.target.value)) }}>
                            <option value="0">Все классы</option>
                            {available.map(g => <option key={g.pk} value={g.pk}>{g.fields.title}</option>)}
                        </select></label>
                    </div>
                    {analysis ? <div>Последняя отмеченная работа четверти. Успеваемость — доля писавших по списку, качество — доля четвёрок и пятёрок среди писавших.</div>
                        : programs ? <div>План включает отмены. В «Дано» входят неотменённые занятия по сегодняшний день включительно. Графы этих занятий учитываются независимо от оценок.</div>
                        : <div>{period[0] === 's' ? 'Семестры для 10–11 классов.' : 'Для 10–11 классов выберите семестр.'}
                        {' '}Берём средневзвешенный балл без округления. Например, 4,59 даёт 4, а 4,60 даёт 5.</div>}
                    {!available.length && <div role="alert">Нет классов для выбранного периода.</div>}
                    {error && <div role="alert">{error}</div>}
                    {preview && <>
                        <div>{preview.title}</div>
                        {!!preview.rows.length && <div className={analysis ? "report-grid analysis-grid" : "report-grid"}>
                            <table><thead><tr>{(analysis ? analysisHeaders : programs ? programHeaders : headers).map(h => <th key={h}>{h}</th>)}</tr></thead>
                                <tbody>{preview.rows.map((row, i) => <tr key={i}>
                                    {row.map((v, j) => <td key={j} className={!analysis && j === 11 && v ? 'missing' : ''}>
                                        {typeof v === 'number' ? v.toLocaleString('ru-RU') : v}
                                    </td>)}
                                </tr>)}</tbody>
                            </table>
                        </div>}
                        {!!preview.notes.length && <div role="status">{programs ? 'Проверьте занятия' : 'Проверьте состав и итоги'}
                            {preview.notes.map((note, i) => <div key={i}>{note}</div>)}
                        </div>}
                    </>}
                </div>
            </div>
            <footer>
                <button disabled={!available.length || busy} onClick={() => request()}>Предпросмотр</button>
                <button disabled={!preview?.rows.length || busy} onClick={() => request(preview?.version)}>Скачать {format}</button>
                {!analysis && <button disabled={!preview || busy} onClick={() => request(preview?.version, 'PDF')}>Скачать PDF</button>}
            </footer>
        </div>
    </Window98>
}
