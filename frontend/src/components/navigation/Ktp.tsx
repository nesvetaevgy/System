import { useState } from 'react'
import { periodFor } from '../../journalSelectors'
import { checkSession, csrfToken } from '../../session'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { Window98 } from '../dialog/Window98'

interface Preview {
    title: string
    version: string
    missing: string[]
    finals: string[]
    checks: string[]
    rows: {
        index: number
        number: string
        topic: string
        plan: string
        fact: string
        note: string
        verify: boolean
        unchanged: boolean
    }[]
}

function Review({ title, items }: { title: string, items: string[] }) {
    return items.length ? <details open>
        <summary>{title} ({items.length})</summary>
        <ul>{items.map((item, i) => <li key={i}>{item}</li>)}</ul>
    </details> : null
}

export default function Ktp(props: {
    selectedSubjectPk: number, selectedClassPk: number, year: number, period: string, close: () => void
}) {
    const { allClasses, allSubjects } = useJournal()
    const [subject, setSubject] = useState(props.selectedSubjectPk)
    const [group, setGroup] = useState(props.selectedClassPk)
    const [period, setPeriod] = useState(props.period)
    const [skip, setSkip] = useState(false)
    const [preview, setPreview] = useState<Preview>()
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const course = allSubjects.find(s => s.pk === subject)
    const groups = allClasses.filter(g => course?.fields.classes_pk.includes(g.pk))
    const current = groups.find(g => g.pk === group) ?? groups[0]
    const senior = periodFor(current?.fields.title ?? '', 1).startsWith('s')
    const periods = senior ? ['s1', 's2'] : ['q1', 'q2', 'q3', 'q4']
    const selected = periods.includes(period) ? period : periods[0]

    function reset() {
        setError('')
        setPreview(undefined)
    }

    async function request(body: URLSearchParams) {
        setBusy(true)
        setError('')
        try {
            await finishEdits()
            const response = await fetch('/interface/ktp', {
                method: 'POST', headers: { 'X-CSRFToken': csrfToken() }, body,
            })
            checkSession(response.status)
            if (!response.ok) {
                const data = await response.json().catch(() => ({}))
                throw new Error(data.error || 'Не удалось получить КТП.')
            }
            if (!body.has('version')) {
                setPreview(await response.json())
                return
            }
            const link = document.createElement('a')
            link.href = URL.createObjectURL(await response.blob())
            link.download = `КТП — ${course?.fields.title} — ${current.fields.title} — ${props.year} — ${selected}.docx`
            link.click()
            setTimeout(() => URL.revokeObjectURL(link.href), 60000)
        } catch (reason) {
            setPreview(undefined)
            setError(reason instanceof Error ? reason.message : 'Не удалось получить КТП.')
        } finally { setBusy(false) }
    }

    return <Window98 title={`КТП · ${props.year}/${props.year + 1}`} cancel={() => !busy && props.close()}>
        <form className="catalog-form performance ktp" onSubmit={event => {
            event.preventDefault()
            const body = new URLSearchParams({ subject: String(subject), group: String(current.pk),
                year: String(props.year), period: selected, skip: skip ? '1' : '0' })
            if (preview && (event.nativeEvent as SubmitEvent).submitter?.getAttribute('name') === 'download') {
                body.set('version', preview.version)
                new FormData(event.currentTarget).getAll('confirm').forEach(id => body.append('confirm', String(id)))
            } else reset()
            void request(body)
        }}>
            <div className="report-filters">
                <label>Предмет<select disabled={busy} value={subject}
                    onChange={e => { reset(); setSubject(Number(e.target.value)) }}>
                    {allSubjects.map(s => <option key={s.pk} value={s.pk}>{s.fields.title}</option>)}
                </select></label>
                <label>Класс<select disabled={busy} value={current?.pk ?? 0}
                    onChange={e => { reset(); setGroup(Number(e.target.value)) }}>
                    {groups.map(g => <option key={g.pk} value={g.pk}>{g.fields.title}</option>)}
                </select></label>
                <label>Период<select disabled={busy} value={selected}
                    onChange={e => { reset(); setPeriod(e.target.value) }}>
                    {periods.map(p => <option key={p} value={p}>{p[1]} {senior ? 'семестр' : 'четверть'}</option>)}
                </select></label>
            </div>
            <label className="ktp-choice"><input type="checkbox" checked={skip} disabled={busy}
                onChange={e => { reset(); setSkip(e.target.checked) }} />Исключить 1 сентября</label>
            {!current && <div>Нет классов для выбранного предмета.</div>}
            {error && <div role="alert">{error}</div>}
            {preview && <>
                <div>{preview.title}. В копию попадут только однозначные и подтверждённые изменения.</div>
                {!!preview.rows.length && <div className="report-grid" tabIndex={0}>
                    <table><thead><tr>{['№', 'Тема в плане', 'План', 'Факт', 'Примечание', 'Действие']
                        .map(h => <th key={h}>{h}</th>)}</tr></thead>
                        <tbody>{preview.rows.map(r => <tr key={r.index}>
                            <td>{r.number}</td><td>{r.topic}</td><td>{r.plan}</td><td>{r.fact}</td><td>{r.note}</td>
                            <td className={r.verify && !r.unchanged ? 'missing' : ''}>
                                {r.unchanged ? 'Без изменений' : r.verify
                                    ? <label className="ktp-choice"><input type="checkbox" name="confirm"
                                        disabled={busy} value={r.index} />Подтверждаю</label> : 'Заполнить'}
                            </td>
                        </tr>)}</tbody>
                    </table>
                </div>}
                <div className="ktp-review">
                    <Review title="Отмены без номера приказа" items={preview.missing} />
                    <Review title="Спорные итоговые" items={preview.finals} />
                    <Review title="Даты для проверки" items={preview.checks} />
                </div>
            </>}
            <footer>
                <button disabled={!current || busy}>Предпросмотр</button>
                <button name="download" disabled={!preview?.rows.length || busy}>Скачать DOCX</button>
            </footer>
        </form>
    </Window98>
}
