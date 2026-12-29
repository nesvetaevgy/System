import axios from 'axios'
import { createContext, FormEvent, MouseEvent, ReactNode, useContext, useState } from 'react'
import { frozen } from '../../freeze'
import { selectStudents } from '../../journalSelectors'
import { isLocal } from '../../session'
import { Pk } from '../../types'
import { useJournal } from '../../useJournal'
import { finishEdits } from '../../utils'
import { useConfirmation, Window98 } from '../dialog/Window98'
import './Catalog.css'

type Kind = 'class' | 'subject' | 'student'
type Target = { kind: Kind, pk?: Pk, anchor?: HTMLElement }
type Pair = { group: Pk, subject: Pk }
const labels = { class: 'класс', subject: 'предмет', student: 'ученика' }
const Open = createContext<(target: Target) => void>(() => undefined)

export function Add({ kind }: { kind: Kind }) {
    const open = useContext(Open)
    const label = 'Добавить ' + labels[kind]
    return isLocal() ? <button type="button" className="button catalog-add" aria-label={label} title={label}
        onClick={() => open({ kind })}>+</button> : null
}

export function useCatalogMenu() {
    const open = useContext(Open)
    return (event: MouseEvent<HTMLElement>, kind: Kind, pk: Pk) => {
        if (!isLocal() || !pk) return
        event.preventDefault()
        open({ kind, pk, anchor: event.target as HTMLElement })
    }
}

export function CatalogProvider({ children, group, subject, selectGroup, selectSubject }: Pair & {
    children: ReactNode
    selectGroup: (pk: Pk) => void
    selectSubject: (pk: Pk) => void
}) {
    const [target, open] = useState<Target>()
    return <Open.Provider value={open}>
        {children}
        {target && <Editor {...target} group={group} subject={subject} close={() => open(undefined)}
            saved={(action, pk) => {
                if (action === 'subject') selectSubject(pk)
                if (action === 'class' || action === 'link') selectGroup(pk)
                open(undefined)
            }} />}
    </Open.Provider>
}

function Editor({ kind, pk, anchor, group, subject, close, saved }: Target & Pair & {
    close: () => void
    saved: (action: string, pk: Pk) => void
}) {
    const { allClasses, allStudents, allSubjects, replaceCatalog, setAllLessons } = useJournal()
    const [menu, setMenu] = useState(!!pk)
    const { ask, confirmation } = useConfirmation()
    const [existing, setExisting] = useState(0)
    const [pending, setPending] = useState<Record<string, unknown>>()
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const student = allStudents.find(item => item.pk === pk)?.fields
    const name = (kind === 'class' ? allClasses : allSubjects).find(item => item.pk === pk)?.fields.title
    const groupName = (id: Pk) => allClasses.find(item => item.pk === id)?.fields.title
    const current = allSubjects.find(item => item.pk === subject)
    const members = new Set(selectStudents(allStudents, group, subject).map(item => item.pk))
    const blocked = student && frozen(student, group)
    const verb = kind === 'student' ? 'Редактировать' : 'Переименовать'
    const title = pending ? 'Вход в Django' : menu ? (kind === 'student' ?
        student?.lastname + ' ' + student?.firstname : name) ?? '' : (pk ? verb : 'Добавить') + ' ' + labels[kind]

    async function submit(data: Record<string, unknown>, login?: FormData) {
        if (busy) return
        setBusy(true)
        setError('')
        try {
            await finishEdits()
            if (login) {
                await axios.post('/interface/catalog_access', login)
                setPending(undefined)
            }
            const result = (await axios.post('/interface/change_catalog', data)).data.result
            replaceCatalog(result.catalog)
            if (result.tasks && Object.keys(result.tasks).length) {
                setAllLessons(rows => rows.map(row => result.tasks[row.pk]
                    ? { ...row, fields: { ...row.fields, tasks: result.tasks[row.pk] } } : row))
            }
            saved(String(data.action), result.pk)
        } catch (err) {
            const response = (err as { response?: { data?: { login?: boolean, error?: string } } }).response?.data
            if (response?.login) setPending(data)
            else setError(response?.error ?? 'Не удалось сохранить. Проверьте соединение.')
        } finally { setBusy(false) }
    }

    function save(event: FormEvent<HTMLFormElement>) {
        event.preventDefault()
        const fields = new FormData(event.currentTarget)
        if (pending) return submit(pending, fields)
        const action = existing ? (kind === 'class' ? 'link' : 'enroll') : kind
        return submit({ action, group, subject, pk: existing || pk, ...Object.fromEntries(fields) })
    }

    async function archive() {
        const scope = kind === 'class' ? 'из всех предметов' : 'из всех классов'
        if (await ask(`Удалить ${labels[kind]} «${name}» ${scope}? Запись перейдёт в архив. Ученики, занятия и оценки сохранятся.`)) {
            await submit({ action: 'archive_' + kind, pk, title: name, confirmed: true })
        }
    }

    return <Window98 key={menu ? 'menu' : 'editor'} title={title}
        anchor={menu && !pending ? anchor : undefined} cancel={() => !busy && close()}>
        {confirmation}
        <form key={pending ? 'authorize' : menu ? 'menu' : 'editor'} className="catalog-form" onSubmit={save}>
            {pending ? <>
                <label>Имя пользователя<input data-initial required name="username" autoComplete="username" /></label>
                <label>Пароль<input required name="password" type="password" autoComplete="current-password" /></label>
            </> : menu ? <>
                <button type="button" disabled={busy} onClick={() => { setMenu(false); setError('') }}>{verb}</button>
                {kind !== 'student' && <button type="button" disabled={busy || !name} onClick={archive}>Удалить</button>}
                {kind === 'student' && <button type="button" disabled={busy}
                    onClick={() => submit({ action: blocked ? 'thaw' : 'freeze', pk, group, subject })}>
                    {blocked ? 'Разморозить' : 'Заморозить'}
                </button>}
            </> : <>
                {kind === 'student' && !pk && <label>Ученик · {groupName(group)} · {current?.fields.title}
                    <select value={existing} onChange={event => setExisting(+event.target.value)}>
                        <option value={0}>Новая запись</option>
                        {allStudents.filter(row => !members.has(row.pk)).map(({ pk: id, fields }) =>
                            <option key={id} value={id}>{fields.lastname} {fields.firstname} {fields.patronymic} · {groupName(fields.class_pk)} · №{id}</option>)}
                    </select>
                </label>}
                {kind === 'class' && !pk && <label>Класс · {current?.fields.title}
                    <select value={existing} onChange={event => setExisting(+event.target.value)}>
                        <option value={0}>Новый класс</option>
                        {allClasses.filter(row => !current?.fields.classes_pk.includes(row.pk)).map(row =>
                            <option key={row.pk} value={row.pk}>{row.fields.title}</option>)}
                    </select>
                </label>}
                {!existing && (kind === 'student' ? <>
                    <label>Фамилия<input name="lastname" maxLength={16} required defaultValue={student?.lastname} /></label>
                    <label>Имя<input name="firstname" maxLength={16} required defaultValue={student?.firstname} /></label>
                    <label>Отчество<input name="patronymic" maxLength={16} defaultValue={student?.patronymic} /></label>
                    {pk && <small>ФИО изменится во всех классах и предметах.</small>}
                </> : <label>Название<input data-initial required name="title" defaultValue={name}
                    maxLength={kind === 'class' ? 8 : 16} /></label>)}
                {kind === 'subject' && !pk && !!group && <small>Первый класс — {groupName(group)}</small>}
            </>}
            {error && <div role="alert">{error}</div>}
            {(!menu || pending) && <footer>
                <button disabled={busy} type="submit">{pending ? 'Войти и сохранить' : 'Сохранить'}</button>
                <button type="button" disabled={busy} onClick={close}>Отмена</button>
            </footer>}
        </form>
    </Window98>
}
