import { KeyboardEvent, useRef, useState } from 'react'
import { Window98 } from './Window98'

const months = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
    'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']
const weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const iso = (date: Date) => date.toISOString().slice(0, 10)
const display = (date: Date) => iso(date).split('-').reverse().join('.')

function shiftMonth(date: Date, count: number) {
    const first = new Date(date)
    first.setUTCDate(1)
    first.setUTCMonth(first.getUTCMonth() + count)
    const last = new Date(first)
    last.setUTCMonth(first.getUTCMonth() + 1, 0)
    first.setUTCDate(Math.min(date.getUTCDate(), last.getUTCDate()))
    return first
}

export function InputDate({ defaultValue, onChange, label = 'Дата занятия', min, max, disabled }: {
    defaultValue: string
    onChange: (value: string) => void
    label?: string
    min?: string
    max?: string
    disabled?: boolean
}) {
    const [anchor, setAnchor] = useState<HTMLButtonElement>()
    const [cursor, setCursor] = useState(() => new Date(defaultValue))
    const [yearText, setYearText] = useState('')
    const active = useRef<HTMLButtonElement>(null)
    const now = new Date()
    const today = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()))
    const year = cursor.getUTCFullYear()
    const month = cursor.getUTCMonth()
    const start = new Date(cursor)
    start.setUTCDate(1)
    start.setUTCDate(1 - (start.getUTCDay() + 6) % 7)
    function outside(day: Date) {
        return !!((min && iso(day) < min) || (max && iso(day) > max))
    }
    function move(next: Date) {
        if (next.getUTCFullYear() < 1 || next.getUTCFullYear() > 9999) return
        if (min && iso(next) < min) next = new Date(min)
        if (max && iso(next) > max) next = new Date(max)
        setCursor(next)
        setYearText(String(next.getUTCFullYear()))
    }
    function choose(date: Date) {
        setAnchor(undefined)
        onChange(iso(date))
    }
    function navigate(event: KeyboardEvent) {
        const offsets: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }
        const next = new Date(cursor)
        if (event.key in offsets) {
            next.setUTCDate(next.getUTCDate() + offsets[event.key])
            move(next)
        } else if (event.key === 'PageUp' || event.key === 'PageDown') {
            move(shiftMonth(cursor, (event.key === 'PageUp' ? -1 : 1) * (event.shiftKey ? 12 : 1)))
        } else return
        event.preventDefault()
        requestAnimationFrame(() => active.current?.focus())
    }
    return <>
        <button type="button" className="input-date" aria-label={label} disabled={disabled} aria-expanded={!!anchor}
            aria-haspopup="dialog" onClick={event => {
                move(new Date(defaultValue))
                setAnchor(event.currentTarget)
            }}>
            {display(new Date(defaultValue))}<span aria-hidden="true">▼</span>
        </button>
        {anchor && <Window98 title="Выбор даты" anchor={anchor} cancel={() => setAnchor(undefined)}>
            <div className="calendar-nav">
                <button type="button" aria-label="Предыдущий месяц" onClick={() => move(shiftMonth(cursor, -1))}>◀</button>
                <select aria-label="Месяц" value={month}
                    onChange={event => move(shiftMonth(cursor, Number(event.target.value) - month))}>
                    {months.map((name, i) => <option key={name} value={i}>{name}</option>)}
                </select>
                <input aria-label="Год" inputMode="numeric" value={yearText} maxLength={4}
                    onFocus={event => event.target.select()} onBlur={() => setYearText(String(year))}
                    onChange={event => {
                        const value = event.target.value.replace(/\D/g, '')
                        setYearText(value)
                        if (value.length === 4 && Number(value)) move(shiftMonth(cursor, (Number(value) - year) * 12))
                    }} />
                <button type="button" aria-label="Следующий месяц" onClick={() => move(shiftMonth(cursor, 1))}>▶</button>
            </div>
            <div className="calendar-grid" onKeyDown={navigate}>
                {weekdays.map(name => <span key={name}>{name}</span>)}
                {Array.from({ length: 42 }, (_, i) => {
                    const day = new Date(start)
                    day.setUTCDate(start.getUTCDate() + i)
                    const focused = day.getTime() === cursor.getTime()
                    return <button type="button" key={i} ref={focused ? active : undefined}
                        data-initial={focused || undefined} tabIndex={focused ? 0 : -1}
                        data-outside={day.getUTCMonth() !== month || undefined}
                        disabled={day.getUTCFullYear() < 1 || day.getUTCFullYear() > 9999 || outside(day)}
                        aria-current={iso(day) === iso(today) ? 'date' : undefined}
                        aria-pressed={iso(day) === defaultValue} aria-label={display(day)}
                        onClick={() => choose(day)}>{day.getUTCDate()}</button>
                })}
            </div>
            <footer>
                <button type="button" disabled={outside(today)} onClick={() => choose(today)}>Сегодня</button>
                <button type="button" onClick={() => setAnchor(undefined)}>Отмена</button>
            </footer>
        </Window98>}
    </>
}
